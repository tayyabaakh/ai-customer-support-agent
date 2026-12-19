from typing import Protocol

from sqlalchemy import select, update
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models import Ticket, TicketClassification
from app.schemas.classification import ClassificationResult
from app.schemas.ticket_classification import TicketClassificationResponse
from app.services.gemini_provider import CLASSIFICATION_PROMPT_VERSION
from app.services.priority_engine import (
    UnsupportedTicketUrgencyError,
    calculate_ticket_priority,
)


class ClassificationProvider(Protocol):
    async def classify(self, customer_message: str) -> ClassificationResult: ...


class TicketNotFoundError(LookupError):
    """Raised when a ticket does not exist."""


class StaleTicketContentError(RuntimeError):
    """Raised when ticket content changes during classification."""


class TicketClassificationPersistenceError(RuntimeError):
    """Raised when classification history and priority cannot be saved."""


def _rollback_or_raise(db: Session) -> None:
    try:
        db.rollback()
    except SQLAlchemyError:
        raise TicketClassificationPersistenceError(
            "Could not persist ticket classification."
        ) from None


async def classify_and_persist_ticket(
    db: Session,
    ticket_id: int,
    provider: ClassificationProvider,
    *,
    commit: bool = True,
) -> TicketClassificationResponse:
    try:
        ticket = db.get(Ticket, ticket_id)
        if ticket is None:
            db.rollback()
            raise TicketNotFoundError("Ticket not found.")

        subject = ticket.subject
        description = ticket.description
        if commit:
            db.rollback()
    except TicketNotFoundError:
        raise
    except SQLAlchemyError:
        _rollback_or_raise(db)
        raise TicketClassificationPersistenceError(
            "Could not persist ticket classification."
        ) from None

    customer_message = f"Subject: {subject}\n\nDescription: {description}"
    classification = await provider.classify(customer_message)
    priority = calculate_ticket_priority(classification)

    try:
        current_ticket = db.scalar(
            select(Ticket)
            .where(Ticket.id == ticket_id)
            .execution_options(populate_existing=True)
        )
        if current_ticket is None:
            db.rollback()
            raise TicketNotFoundError("Ticket not found.")

        if (
            current_ticket.subject != subject
            or current_ticket.description != description
        ):
            db.rollback()
            raise StaleTicketContentError(
                "Ticket content changed during classification."
            )

        history_record = TicketClassification(
            ticket_id=ticket_id,
            intent=classification.intent.value,
            category=classification.category.value,
            sentiment=classification.sentiment.value,
            urgency=classification.urgency.value,
            priority=priority,
            confidence=classification.confidence,
            extracted_entities=[
                entity.model_dump(mode="json")
                for entity in classification.extracted_entities
            ],
            reasoning_summary=classification.reasoning_summary,
            suggested_action=classification.suggested_action,
            model_name=settings.gemini_model,
            prompt_version=CLASSIFICATION_PROMPT_VERSION,
        )
        db.add(history_record)

        priority_update = db.execute(
            update(Ticket)
            .where(
                Ticket.id == ticket_id,
                Ticket.subject == subject,
                Ticket.description == description,
            )
            .values(priority=priority)
        )
        if priority_update.rowcount != 1:
            db.rollback()
            try:
                latest_ticket = db.get(Ticket, ticket_id)
            except SQLAlchemyError:
                _rollback_or_raise(db)
                raise TicketClassificationPersistenceError(
                    "Could not persist ticket classification."
                ) from None

            if latest_ticket is None:
                db.rollback()
                raise TicketNotFoundError("Ticket not found.")

            db.rollback()
            raise StaleTicketContentError(
                "Ticket content changed during classification."
            )

        db.flush()
        db.refresh(history_record)
        response = TicketClassificationResponse.model_validate(history_record)
        if commit:
            db.commit()
        return response
    except (TicketNotFoundError, StaleTicketContentError):
        db.rollback()
        raise
    except SQLAlchemyError:
        _rollback_or_raise(db)
        raise TicketClassificationPersistenceError(
            "Could not persist ticket classification."
        ) from None
