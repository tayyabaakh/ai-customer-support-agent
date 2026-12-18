from datetime import datetime, timezone
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, Query, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.dependencies.database import get_db
from app.models import Customer, Ticket, TicketStatus, User
from app.schemas.ticket import (
    TicketCreate,
    TicketListResponse,
    TicketRead,
    TicketUpdate,
)

router = APIRouter(prefix="/tickets", tags=["Tickets"])
DbSession = Annotated[Session, Depends(get_db)]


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
def create_ticket(payload: TicketCreate, db: DbSession) -> Ticket:
    _validate_customer(db, payload.customer_id)
    _validate_assigned_user(db, payload.assigned_user_id)

    ticket = Ticket(**payload.model_dump(), resolved_at=None)
    db.add(ticket)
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


@router.get("", response_model=TicketListResponse)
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


@router.get("/{ticket_id}", response_model=TicketRead)
def get_ticket(
    ticket_id: Annotated[int, Path(gt=0)],
    db: DbSession,
) -> Ticket:
    return _get_ticket_or_404(db, ticket_id)


@router.patch("/{ticket_id}", response_model=TicketRead)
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
