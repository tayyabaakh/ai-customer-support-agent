from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Integer,
    JSON,
    Text,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin
from app.models.enums import TicketResponseDraftStatus

if TYPE_CHECKING:
    from app.models.ticket import Ticket


class TicketResponseDraft(TimestampMixin, Base):
    __tablename__ = "ticket_response_drafts"
    __table_args__ = (
        CheckConstraint(
            "status IN ('pending_approval', 'approved', 'rejected')",
            name="ck_ticket_response_drafts_status",
        ),
        CheckConstraint(
            "("
            "status = 'pending_approval' AND approved_at IS NULL "
            "AND rejected_at IS NULL"
            ") OR ("
            "status = 'approved' AND approved_at IS NOT NULL "
            "AND rejected_at IS NULL AND rejection_reason IS NULL"
            ") OR ("
            "status = 'rejected' AND approved_at IS NULL "
            "AND rejected_at IS NOT NULL"
            ")",
            name="ck_ticket_response_drafts_lifecycle",
        ),
        CheckConstraint(
            "rejection_reason IS NULL OR length(rejection_reason) <= 1000",
            name="ck_ticket_response_drafts_rejection_reason_length",
        ),
        Index(
            "ix_ticket_response_drafts_ticket_id_created_at",
            "ticket_id",
            "created_at",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    ticket_id: Mapped[int] = mapped_column(
        ForeignKey("tickets.id", ondelete="CASCADE"),
        nullable=False,
    )
    response_text: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[TicketResponseDraftStatus] = mapped_column(
        Enum(
            TicketResponseDraftStatus,
            name="ticket_response_draft_status",
            native_enum=False,
            values_callable=lambda enum_cls: [member.value for member in enum_cls],
        ),
        nullable=False,
        default=TicketResponseDraftStatus.PENDING_APPROVAL,
        server_default=TicketResponseDraftStatus.PENDING_APPROVAL.value,
    )
    answerable: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
    )
    source_metadata: Mapped[list[dict[str, Any]]] = mapped_column(
        JSON,
        nullable=False,
        default=list,
        server_default=text("'[]'"),
    )
    generated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    approved_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    rejected_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    rejection_reason: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    ticket: Mapped[Ticket] = relationship(back_populates="response_drafts")
