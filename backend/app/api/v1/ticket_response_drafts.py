import logging
from typing import Annotated, NoReturn

from fastapi import APIRouter, Body, Depends, HTTPException, Path, Query, status
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.dependencies.auth import require_roles
from app.dependencies.answer_generation import get_answer_generation_service
from app.dependencies.database import get_db
from app.dependencies.embeddings import get_embedding_service
from app.dependencies.integration_auth import (
    N8nIntegrationPrincipal,
    StaffOrIntegrationPrincipal,
    require_staff_or_n8n_integration,
)
from app.dependencies.qdrant import get_qdrant_store
from app.models import (
    Ticket,
    TicketResponseDraft,
    TicketSource,
    UserRole,
)
from app.api.v1.idempotency import (
    IdempotencyKey,
    claim_request_idempotency,
    mark_idempotency_result,
)
from app.schemas.ticket_response_draft import (
    TicketResponseDraftApprovalRequest,
    TicketResponseDraftApprovalResponse,
    TicketResponseDraftDetail,
    TicketResponseDraftGenerationResponse,
    TicketResponseDraftListResponse,
    TicketResponseDraftRejectionRequest,
    TicketResponseDraftRejectionResponse,
)
from app.services.knowledge_base.answer_generation import (
    AnswerGenerationError,
    AnswerGenerationTimeoutError,
    GeminiAnswerGenerationService,
)
from app.services.knowledge_base.embeddings import (
    EmbeddingError,
    EmbeddingTimeoutError,
    GeminiEmbeddingService,
)
from app.services.knowledge_base.qdrant_store import QdrantStore, QdrantStoreError
from app.services.ticket_response_service import (
    TicketContentChangedError,
    TicketNotFoundError,
    TicketResponseDraftNotFoundError,
    TicketResponseDraftStateError,
    TicketResponseError,
    TicketResponseInputError,
    TicketResponsePersistenceError,
    TicketResponseService,
)

logger = logging.getLogger(__name__)


router = APIRouter(
    prefix="/tickets",
    tags=["Ticket Response Drafts"],
)
DbSession = Annotated[Session, Depends(get_db)]
EmbeddingService = Annotated[
    GeminiEmbeddingService,
    Depends(get_embedding_service),
]
KnowledgeStore = Annotated[QdrantStore, Depends(get_qdrant_store)]
AnswerGenerationService = Annotated[
    GeminiAnswerGenerationService,
    Depends(get_answer_generation_service),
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
MAX_DRAFT_PAGE_SIZE = 100


def _service(
    db: Session,
    embedding_service: GeminiEmbeddingService,
    qdrant_store: QdrantStore,
    answer_generation_service: GeminiAnswerGenerationService,
) -> TicketResponseService:
    return TicketResponseService(
        db,
        embedding_service,
        qdrant_store,
        answer_generation_service,
    )


def _raise_api_error(error: Exception) -> NoReturn:
    if isinstance(error, (TicketNotFoundError, TicketResponseDraftNotFoundError)):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(error),
        ) from None
    if isinstance(error, TicketContentChangedError):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Ticket content changed while generating the response. Retry.",
        ) from None
    if isinstance(error, TicketResponseDraftStateError):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(error),
        ) from None
    if isinstance(error, TicketResponseInputError):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(error),
        ) from None
    if isinstance(error, (EmbeddingTimeoutError, AnswerGenerationTimeoutError)):
        raise HTTPException(
            status_code=status.HTTP_504_GATEWAY_TIMEOUT,
            detail="AI response drafting timed out.",
        ) from None
    if isinstance(error, EmbeddingError):
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Knowledge query embedding is unavailable.",
        ) from None
    if isinstance(error, AnswerGenerationError):
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="AI response drafting is unavailable.",
        ) from None
    if isinstance(error, QdrantStoreError):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Knowledge search is unavailable.",
        ) from None
    if isinstance(error, (TicketResponsePersistenceError, SQLAlchemyError)):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Ticket response draft storage is unavailable.",
        ) from None
    if isinstance(error, TicketResponseError):
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Ticket response draft operation failed.",
        ) from None
    logger.error(
        "operation=ticket_response_api event=failed exception_class=%s",
        type(error).__name__,
        extra={
            "operation": "ticket_response_api",
            "event": "failed",
            "exception_class": type(error).__name__,
        },
    )
    raise HTTPException(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        detail="Ticket response draft operation failed.",
    ) from None


@router.post(
    "/{ticket_id}/draft-response",
    response_model=TicketResponseDraftGenerationResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Generate a ticket response draft",
    description=(
        "Creates a persistent draft for authenticated staff review. This "
        "endpoint does not send messages."
    ),
)
async def generate_ticket_response_draft(
    ticket_id: Annotated[int, Path(gt=0)],
    principal: StaffOrIntegration,
    db: DbSession,
    embedding_service: EmbeddingService,
    qdrant_store: KnowledgeStore,
    answer_generation_service: AnswerGenerationService,
    idempotency_key: IdempotencyKey = None,
) -> TicketResponseDraftGenerationResponse:
    idempotency_record, replay = claim_request_idempotency(
        db,
        principal,
        idempotency_key,
        operation="ticket_draft_response",
        resource_scope=str(ticket_id),
        payload={"ticket_id": ticket_id},
    )
    if isinstance(principal, N8nIntegrationPrincipal):
        try:
            ticket = db.get(Ticket, ticket_id)
        except SQLAlchemyError as error:
            if idempotency_record is not None:
                db.rollback()
            _raise_api_error(error)
        if ticket is not None and ticket.source is not TicketSource.WEBSITE:
            if idempotency_record is not None:
                db.rollback()
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Integration credentials may only access website tickets.",
            )
    if replay:
        if (
            idempotency_record is None
            or idempotency_record.result_type != "draft"
            or idempotency_record.result_id is None
        ):
            db.rollback()
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Idempotency service is unavailable.",
            )
        try:
            draft = db.get(
                TicketResponseDraft,
                idempotency_record.result_id,
            )
        except SQLAlchemyError:
            db.rollback()
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Ticket response draft storage is unavailable.",
            ) from None
        if draft is None:
            db.rollback()
            raise HTTPException(
                status_code=status.HTTP_410_GONE,
                detail="The original idempotent result is no longer available.",
            )
        return TicketResponseDraftGenerationResponse.model_validate(draft)

    try:
        result = await _service(
            db,
            embedding_service,
            qdrant_store,
            answer_generation_service,
        ).generate_draft(
            ticket_id,
            commit=idempotency_record is None,
        )
        mark_idempotency_result(
            idempotency_record,
            result_type="draft",
            result_id=result.id,
        )
        if idempotency_record is not None:
            db.commit()
        return result
    except (
        TicketResponseError,
        EmbeddingError,
        AnswerGenerationError,
        QdrantStoreError,
        SQLAlchemyError,
    ) as error:
        if idempotency_record is not None:
            db.rollback()
        _raise_api_error(error)
    except Exception as error:
        if idempotency_record is not None:
            db.rollback()
        _raise_api_error(error)


@router.get(
    "/{ticket_id}/drafts",
    response_model=TicketResponseDraftListResponse,
    dependencies=[StaffRoles],
    description="Requires an authenticated administrator or support agent.",
)
def list_ticket_response_drafts(
    ticket_id: Annotated[int, Path(gt=0)],
    db: DbSession,
    limit: Annotated[int, Query(ge=1, le=MAX_DRAFT_PAGE_SIZE)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> TicketResponseDraftListResponse:
    try:
        return TicketResponseService(db).list_drafts(
            ticket_id,
            limit=limit,
            offset=offset,
        )
    except (TicketResponseError, SQLAlchemyError) as error:
        _raise_api_error(error)
    except Exception as error:
        _raise_api_error(error)


@router.get(
    "/{ticket_id}/drafts/{draft_id}",
    response_model=TicketResponseDraftDetail,
    dependencies=[StaffRoles],
    description="Requires an authenticated administrator or support agent.",
)
def get_ticket_response_draft(
    ticket_id: Annotated[int, Path(gt=0)],
    draft_id: Annotated[int, Path(gt=0)],
    db: DbSession,
) -> TicketResponseDraftDetail:
    try:
        return TicketResponseService(db).get_draft(ticket_id, draft_id)
    except (TicketResponseError, SQLAlchemyError) as error:
        _raise_api_error(error)
    except Exception as error:
        _raise_api_error(error)


@router.post(
    "/{ticket_id}/drafts/{draft_id}/approve",
    response_model=TicketResponseDraftApprovalResponse,
    dependencies=[StaffRoles],
    description=(
        "Marks a pending draft approved; it does not send the response. "
        "Requires an authenticated administrator or support agent."
    ),
)
def approve_ticket_response_draft(
    ticket_id: Annotated[int, Path(gt=0)],
    draft_id: Annotated[int, Path(gt=0)],
    payload: Annotated[TicketResponseDraftApprovalRequest, Body()],
    db: DbSession,
) -> TicketResponseDraftApprovalResponse:
    try:
        return TicketResponseService(db).approve_draft(ticket_id, draft_id)
    except (TicketResponseError, SQLAlchemyError) as error:
        _raise_api_error(error)
    except Exception as error:
        _raise_api_error(error)


@router.post(
    "/{ticket_id}/drafts/{draft_id}/reject",
    response_model=TicketResponseDraftRejectionResponse,
    dependencies=[StaffRoles],
    description=(
        "Marks a pending draft rejected; no customer message is sent. "
        "Requires an authenticated administrator or support agent."
    ),
)
def reject_ticket_response_draft(
    ticket_id: Annotated[int, Path(gt=0)],
    draft_id: Annotated[int, Path(gt=0)],
    payload: TicketResponseDraftRejectionRequest,
    db: DbSession,
) -> TicketResponseDraftRejectionResponse:
    try:
        return TicketResponseService(db).reject_draft(
            ticket_id,
            draft_id,
            reason=payload.reason,
        )
    except (TicketResponseError, SQLAlchemyError) as error:
        _raise_api_error(error)
    except Exception as error:
        _raise_api_error(error)
