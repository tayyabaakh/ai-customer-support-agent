from datetime import datetime, timezone
from typing import Annotated
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Path, Query, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.api.v1.idempotency import (
    IdempotencyKey,
    claim_request_idempotency,
    mark_idempotency_result,
)
from app.dependencies.auth import require_roles
from app.dependencies.classification import get_classification_provider
from app.dependencies.database import get_db
from app.dependencies.integration_auth import (
    N8nIntegrationPrincipal,
    StaffOrIntegrationPrincipal,
    require_staff_or_n8n_integration,
)
from app.models import (
    Customer,
    Ticket,
    TicketClassification,
    TicketSource,
    TicketStatus,
    User,
    UserRole,
)
from app.schemas.ticket import (
    TicketCreate,
    TicketListResponse,
    TicketRead,
    TicketUpdate,
)
from app.schemas.ticket_classification import (
    TicketClassificationListResponse,
    TicketClassificationResponse,
)
from app.services.gemini_provider import (
    ClassificationBlockedError,
    ClassificationInputError,
    ClassificationProviderError,
    ClassificationResponseError,
    ClassificationTimeoutError,
    GeminiClassificationProvider,
)
from app.services.priority_engine import UnsupportedTicketUrgencyError
from app.services.ticket_classification_service import (
    StaleTicketContentError,
    TicketClassificationPersistenceError,
    TicketNotFoundError,
    classify_and_persist_ticket,
)

router = APIRouter(
    prefix="/tickets",
    tags=["Tickets"],
)
DbSession = Annotated[Session, Depends(get_db)]
ClassificationProvider = Annotated[
    GeminiClassificationProvider,
    Depends(get_classification_provider),
]
StaffOrIntegration = Annotated[
    StaffOrIntegrationPrincipal,
    Depends(require_staff_or_n8n_integration),
]
StaffRoles = Depends(
    require_roles(
        UserRole.ADMIN,
        UserRole.SUPPORT_AGENT,
    )
)


def _get_ticket_or_404(db: Session, ticket_id: int) -> Ticket:
    ticket = db.get(Ticket, ticket_id)
    if ticket is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Ticket not found.",
        )
    return ticket


def _validate_customer(db: Session, customer_id: int) -> None:
    if db.get(Customer, customer_id) is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Customer not found.",
        )


def _validate_assigned_user(db: Session, assigned_user_id: int | None) -> None:
    if assigned_user_id is not None and db.get(User, assigned_user_id) is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Assigned user not found.",
        )


@router.post(
    "",
    response_model=TicketRead,
    status_code=status.HTTP_201_CREATED,
)
def create_ticket(
    payload: TicketCreate,
    principal: StaffOrIntegration,
    db: DbSession,
    idempotency_key: IdempotencyKey = None,
) -> Ticket:
    if (
        isinstance(principal, N8nIntegrationPrincipal)
        and payload.source is not TicketSource.WEBSITE
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Integration credentials may only create website tickets.",
        )

    ticket_fields = payload.model_dump(exclude={"ticket_number"})
    idempotency_payload = payload.model_dump(
        mode="json",
        exclude={"ticket_number"},
    )
    idempotency_record, replay = claim_request_idempotency(
        db,
        principal,
        idempotency_key,
        operation="ticket_create",
        resource_scope="website",
        payload=idempotency_payload,
    )
    if replay:
        if (
            idempotency_record is None
            or idempotency_record.result_type != "ticket"
            or idempotency_record.result_id is None
        ):
            db.rollback()
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Idempotency service is unavailable.",
            )
        try:
            ticket = db.get(Ticket, idempotency_record.result_id)
        except SQLAlchemyError:
            db.rollback()
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Ticket storage is unavailable.",
            ) from None
        if ticket is None:
            db.rollback()
            raise HTTPException(
                status_code=status.HTTP_410_GONE,
                detail="The original idempotent result is no longer available.",
            )
        return ticket

    try:
        _validate_customer(db, payload.customer_id)
        _validate_assigned_user(db, payload.assigned_user_id)
    except HTTPException:
        if idempotency_record is not None:
            db.rollback()
        raise

    ticket = Ticket(
        ticket_number=f"TKT-{uuid4().hex.upper()}",
        **ticket_fields,
        resolved_at=None,
    )
    db.add(ticket)
    try:
        if idempotency_record is None:
            db.commit()
            db.refresh(ticket)
        else:
            db.flush()
            db.refresh(ticket)
            mark_idempotency_result(
                idempotency_record,
                result_type="ticket",
                result_id=ticket.id,
            )
            db.commit()
    except IntegrityError as error:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Ticket conflicts with existing data.",
        ) from error
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Ticket storage is unavailable.",
        ) from None

    return ticket


@router.get(
    "",
    response_model=TicketListResponse,
    dependencies=[StaffRoles],
)
def list_tickets(
    db: DbSession,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> TicketListResponse:
    total = db.execute(select(func.count()).select_from(Ticket)).scalar_one()
    tickets = db.scalars(
        select(Ticket)
        .order_by(Ticket.created_at.desc(), Ticket.id.desc())
        .offset(offset)
        .limit(limit)
    ).all()
    return TicketListResponse(
        items=tickets,
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/{ticket_id}",
    response_model=TicketRead,
    dependencies=[StaffRoles],
)
def get_ticket(
    ticket_id: Annotated[int, Path(gt=0)],
    db: DbSession,
) -> Ticket:
    return _get_ticket_or_404(db, ticket_id)


@router.get(
    "/{ticket_id}/classifications",
    response_model=TicketClassificationListResponse,
    dependencies=[StaffRoles],
)
def list_ticket_classifications(
    ticket_id: Annotated[int, Path(gt=0)],
    db: DbSession,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> TicketClassificationListResponse:
    _get_ticket_or_404(db, ticket_id)

    classification_filter = TicketClassification.ticket_id == ticket_id
    total = db.execute(
        select(func.count())
        .select_from(TicketClassification)
        .where(classification_filter)
    ).scalar_one()
    classifications = db.scalars(
        select(TicketClassification)
        .where(classification_filter)
        .order_by(
            TicketClassification.created_at.desc(),
            TicketClassification.id.desc(),
        )
        .offset(offset)
        .limit(limit)
    ).all()
    return TicketClassificationListResponse(
        items=classifications,
        total=total,
        limit=limit,
        offset=offset,
    )


@router.patch(
    "/{ticket_id}",
    response_model=TicketRead,
    dependencies=[StaffRoles],
)
def update_ticket(
    payload: TicketUpdate,
    ticket_id: Annotated[int, Path(gt=0)],
    db: DbSession,
) -> Ticket:
    ticket = _get_ticket_or_404(db, ticket_id)
    changes = payload.model_dump(exclude_unset=True)

    if "assigned_user_id" in changes:
        _validate_assigned_user(db, changes["assigned_user_id"])

    if "status" in changes:
        new_status = changes["status"]
        if new_status == TicketStatus.RESOLVED:
            if ticket.status != TicketStatus.RESOLVED:
                ticket.resolved_at = datetime.now(timezone.utc)
        elif ticket.status == TicketStatus.RESOLVED:
            ticket.resolved_at = None

    for field_name, value in changes.items():
        setattr(ticket, field_name, value)

    try:
        db.commit()
    except IntegrityError as error:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Ticket conflicts with existing data.",
        ) from error

    db.refresh(ticket)
    return ticket


@router.post(
    "/{ticket_id}/classify",
    response_model=TicketClassificationResponse,
)
async def classify_ticket_endpoint(
    ticket_id: Annotated[int, Path(gt=0)],
    principal: StaffOrIntegration,
    db: DbSession,
    provider: ClassificationProvider,
    idempotency_key: IdempotencyKey = None,
) -> TicketClassificationResponse:
    idempotency_record, replay = claim_request_idempotency(
        db,
        principal,
        idempotency_key,
        operation="ticket_classify",
        resource_scope=str(ticket_id),
        payload={"ticket_id": ticket_id},
    )
    if isinstance(principal, N8nIntegrationPrincipal):
        try:
            ticket = _get_ticket_or_404(db, ticket_id)
        except HTTPException:
            if idempotency_record is not None:
                db.rollback()
            raise
        if ticket.source is not TicketSource.WEBSITE:
            db.rollback()
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Integration credentials may only access website tickets.",
            )
    if replay:
        if (
            idempotency_record is None
            or idempotency_record.result_type != "classification"
            or idempotency_record.result_id is None
        ):
            db.rollback()
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Idempotency service is unavailable.",
            )
        try:
            classification = db.get(
                TicketClassification,
                idempotency_record.result_id,
            )
        except SQLAlchemyError:
            db.rollback()
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Ticket classification storage is unavailable.",
            ) from None
        if classification is None:
            db.rollback()
            raise HTTPException(
                status_code=status.HTTP_410_GONE,
                detail="The original idempotent result is no longer available.",
            )
        return TicketClassificationResponse.model_validate(classification)
    try:
        result = await classify_and_persist_ticket(
            db,
            ticket_id,
            provider,
            commit=idempotency_record is None,
        )
        mark_idempotency_result(
            idempotency_record,
            result_type="classification",
            result_id=result.id,
        )
        if idempotency_record is not None:
            db.commit()
        return result
    except TicketNotFoundError:
        if idempotency_record is not None:
            db.rollback()
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Ticket not found.",
        ) from None
    except StaleTicketContentError:
        if idempotency_record is not None:
            db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Ticket content changed during classification. Retry the request.",
        ) from None
    except ClassificationTimeoutError:
        if idempotency_record is not None:
            db.rollback()
        raise HTTPException(
            status_code=status.HTTP_504_GATEWAY_TIMEOUT,
            detail="Ticket classification timed out.",
        ) from None
    except (
        ClassificationProviderError,
        ClassificationBlockedError,
        ClassificationResponseError,
        UnsupportedTicketUrgencyError,
    ):
        if idempotency_record is not None:
            db.rollback()
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Ticket classification could not be completed.",
        ) from None
    except ClassificationInputError:
        if idempotency_record is not None:
            db.rollback()
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Ticket content cannot be classified.",
        ) from None
    except TicketClassificationPersistenceError:
        if idempotency_record is not None:
            db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Could not persist ticket classification.",
        ) from None
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Ticket classification storage is unavailable.",
        ) from None
