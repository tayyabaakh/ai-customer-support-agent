from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Enum,
    Float,
    ForeignKey,
    Index,
    Integer,
    JSON,
    String,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base
from app.models.enums import TicketPriority

if TYPE_CHECKING:
    from app.models.ticket import Ticket


class TicketClassification(Base):
    __tablename__ = "ticket_classifications"
    __table_args__ = (
        CheckConstraint(
            "intent IN ("
            "'general_inquiry', 'complaint', 'refund_request', 'return_request', "
            "'order_status', 'technical_support', 'account_issue', "
            "'cancellation_request', 'product_information', 'other'"
            ")",
            name="ck_ticket_classifications_intent",
        ),
        CheckConstraint(
            "category IN ("
            "'billing', 'shipping', 'product', 'technical', 'account', "
            "'returns', 'general'"
            ")",
            name="ck_ticket_classifications_category",
        ),
        CheckConstraint(
            "sentiment IN ('positive', 'neutral', 'negative', 'mixed')",
            name="ck_ticket_classifications_sentiment",
        ),
        CheckConstraint(
            "urgency IN ('low', 'medium', 'high', 'critical')",
            name="ck_ticket_classifications_urgency",
        ),
        CheckConstraint(
            "priority IN ('low', 'medium', 'high', 'urgent')",
            name="ck_ticket_classifications_priority",
        ),
        CheckConstraint(
            "confidence >= 0 AND confidence <= 1",
            name="ck_ticket_classifications_confidence",
        ),
        Index(
            "ix_ticket_classifications_ticket_id_created_at",
            "ticket_id",
            "created_at",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    ticket_id: Mapped[int] = mapped_column(
        ForeignKey("tickets.id", ondelete="CASCADE"),
        nullable=False,
    )
    intent: Mapped[str] = mapped_column(String(50), nullable=False)
    category: Mapped[str] = mapped_column(String(50), nullable=False)
    sentiment: Mapped[str] = mapped_column(String(20), nullable=False)
    urgency: Mapped[str] = mapped_column(String(20), nullable=False)
    priority: Mapped[TicketPriority] = mapped_column(
        Enum(
            TicketPriority,
            name="ticket_priority",
            native_enum=False,
            values_callable=lambda enum_cls: [member.value for member in enum_cls],
        ),
        nullable=False,
    )
    confidence: Mapped[float] = mapped_column(Float, nullable=False)
    extracted_entities: Mapped[list[dict[str, str]]] = mapped_column(
        JSON,
        nullable=False,
        default=list,
        server_default=text("'[]'"),
    )
    reasoning_summary: Mapped[str] = mapped_column(String(300), nullable=False)
    suggested_action: Mapped[str] = mapped_column(String(500), nullable=False)
    model_name: Mapped[str] = mapped_column(String(100), nullable=False)
    prompt_version: Mapped[str] = mapped_column(String(50), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    ticket: Mapped[Ticket] = relationship(back_populates="classifications")
