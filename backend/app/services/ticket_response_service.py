import logging
from collections.abc import Sequence
from datetime import datetime, timezone
from typing import Protocol

from sqlalchemy import func, select, update
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session
from pydantic import ValidationError

from app.core.config import settings
from app.models import (
    Ticket,
    TicketClassification,
    TicketResponseDraft,
    TicketResponseDraftStatus,
)
from app.schemas.knowledge_search import (
    MAX_KNOWLEDGE_QUERY_LENGTH,
    KnowledgeSearchResult,
)
from app.schemas.ticket_response_draft import (
    TicketResponseDraftApprovalResponse,
    TicketResponseDraftDetail,
    TicketResponseDraftGenerationResponse,
    TicketResponseDraftListResponse,
    TicketResponseDraftRejectionResponse,
)
from app.services.knowledge_base.answer_generation import (
    INSUFFICIENT_INFORMATION_ANSWER,
    GeneratedAnswer,
)
from app.services.knowledge_base.embeddings import GeminiEmbeddingService
from app.services.knowledge_base.qdrant_store import QdrantStore
from app.services.knowledge_base.retrieval import (
    KnowledgeBaseRetrievalService,
)
from app.services.knowledge_base.sources import build_knowledge_sources

logger = logging.getLogger(__name__)


class AnswerGenerator(Protocol):
    async def generate_answer(
        self,
        query: str,
        passages: Sequence[KnowledgeSearchResult],
    ) -> GeneratedAnswer: ...


class TicketResponseError(Exception):
    """Base exception for ticket response draft operations."""


class TicketNotFoundError(TicketResponseError):
    """Raised when the requested ticket does not exist."""


class TicketResponseDraftNotFoundError(TicketResponseError):
    """Raised when the requested draft does not belong to the ticket."""


class TicketResponseInputError(TicketResponseError):
    """Raised when ticket content cannot be used for knowledge retrieval."""


class TicketContentChangedError(TicketResponseError):
    """Raised when ticket issue content changes during draft generation."""


class TicketResponseDraftStateError(TicketResponseError):
    """Raised when a draft is not in a state that permits the transition."""


class TicketResponsePersistenceError(TicketResponseError):
    """Raised when draft history cannot be read or persisted."""


class TicketResponseService:
    def __init__(
        self,
        db: Session,
        embedding_service: GeminiEmbeddingService | None = None,
        qdrant_store: QdrantStore | None = None,
        answer_generator: AnswerGenerator | None = None,
    ) -> None:
        self._db = db
        self._retrieval = None
        if embedding_service is not None and qdrant_store is not None:
            self._retrieval = KnowledgeBaseRetrievalService(
                db,
                embedding_service,
                qdrant_store,
                default_limit=min(settings.rag_retrieval_top_k, 20),
            )
        self._answer_generator = answer_generator

    async def generate_draft(
        self,
        ticket_id: int,
        *,
        commit: bool = True,
    ) -> TicketResponseDraftGenerationResponse:
        if self._retrieval is None or self._answer_generator is None:
            raise RuntimeError(
                "Ticket response generation dependencies are not configured."
            )
        subject, description, retrieval_query = self._load_ticket_context(
            ticket_id,
            preserve_transaction=not commit,
        )
        customer_issue = f"Subject: {subject}\n\nDescription: {description}"

        retrieval = await self._retrieval.search(retrieval_query)
        sources = build_knowledge_sources(retrieval.results)
        if retrieval.results:
            generated = await self._answer_generator.generate_answer(
                customer_issue,
                retrieval.results,
            )
            response_text = (
                generated.answer
                if generated.answerable
                else INSUFFICIENT_INFORMATION_ANSWER
            )
            answerable = generated.answerable
        else:
            response_text = INSUFFICIENT_INFORMATION_ANSWER
            answerable = False

        source_metadata = [
            source.model_dump(mode="json")
            for source in sources
        ]
        return self._persist_draft(
            ticket_id=ticket_id,
            subject=subject,
            description=description,
            response_text=response_text,
            answerable=answerable,
            source_metadata=source_metadata,
            commit=commit,
        )

    def list_drafts(
        self,
        ticket_id: int,
        *,
        limit: int,
        offset: int,
    ) -> TicketResponseDraftListResponse:
        try:
            self._require_ticket(ticket_id)
            total = self._db.execute(
                select(func.count())
                .select_from(TicketResponseDraft)
                .where(TicketResponseDraft.ticket_id == ticket_id)
            ).scalar_one()
            drafts = self._db.scalars(
                select(TicketResponseDraft)
                .where(TicketResponseDraft.ticket_id == ticket_id)
                .order_by(
                    TicketResponseDraft.created_at.desc(),
                    TicketResponseDraft.id.desc(),
                )
                .offset(offset)
                .limit(limit)
            ).all()
            return TicketResponseDraftListResponse(
                items=[
                    TicketResponseDraftDetail.model_validate(draft)
                    for draft in drafts
                ],
                total=total,
                limit=limit,
                offset=offset,
            )
        except (TicketNotFoundError, TicketResponsePersistenceError):
            raise
        except (SQLAlchemyError, ValidationError) as error:
            self._raise_persistence_error(
                "ticket_response_draft_list",
                error,
            )

    def get_draft(
        self,
        ticket_id: int,
        draft_id: int,
    ) -> TicketResponseDraftDetail:
        try:
            draft = self._db.scalar(
                select(TicketResponseDraft).where(
                    TicketResponseDraft.ticket_id == ticket_id,
                    TicketResponseDraft.id == draft_id,
                )
            )
            if draft is None:
                raise TicketResponseDraftNotFoundError(
                    "Response draft not found."
                )
            return TicketResponseDraftDetail.model_validate(draft)
        except TicketResponseDraftNotFoundError:
            raise
        except (SQLAlchemyError, ValidationError) as error:
            self._raise_persistence_error(
                "ticket_response_draft_read",
                error,
            )

    def approve_draft(
        self,
        ticket_id: int,
        draft_id: int,
    ) -> TicketResponseDraftApprovalResponse:
        now = datetime.now(timezone.utc)
        return self._transition_draft(
            ticket_id,
            draft_id,
            status=TicketResponseDraftStatus.APPROVED,
            timestamp_field="approved_at",
            timestamp=now,
            rejection_reason=None,
            response_schema=TicketResponseDraftApprovalResponse,
        )

    def reject_draft(
        self,
        ticket_id: int,
        draft_id: int,
        *,
        reason: str | None,
    ) -> TicketResponseDraftRejectionResponse:
        now = datetime.now(timezone.utc)
        return self._transition_draft(
            ticket_id,
            draft_id,
            status=TicketResponseDraftStatus.REJECTED,
            timestamp_field="rejected_at",
            timestamp=now,
            rejection_reason=reason,
            response_schema=TicketResponseDraftRejectionResponse,
        )

    def _load_ticket_context(
        self,
        ticket_id: int,
        *,
        preserve_transaction: bool = False,
    ) -> tuple[str, str, str]:
        try:
            ticket = self._db.get(Ticket, ticket_id)
            if ticket is None:
                self._rollback_or_raise()
                raise TicketNotFoundError("Ticket not found.")

            subject = ticket.subject
            description = ticket.description
            classification = self._db.execute(
                select(
                    TicketClassification.intent,
                    TicketClassification.category,
                )
                .where(TicketClassification.ticket_id == ticket_id)
                .order_by(
                    TicketClassification.created_at.desc(),
                    TicketClassification.id.desc(),
                )
                .limit(1)
            ).one_or_none()
        except TicketNotFoundError:
            raise
        except SQLAlchemyError as error:
            self._raise_persistence_error("ticket_response_context", error)

        if not preserve_transaction:
            try:
                self._db.rollback()
            except SQLAlchemyError as error:
                self._raise_persistence_error("ticket_response_context", error)

        customer_issue = f"Subject: {subject}\n\nDescription: {description}"
        if len(customer_issue) > MAX_KNOWLEDGE_QUERY_LENGTH:
            raise TicketResponseInputError(
                "Ticket subject and description exceed the supported query length."
            )

        retrieval_query = customer_issue
        if classification is not None:
            classification_context = (
                f"\n\nClassification context: intent={classification.intent}; "
                f"category={classification.category}"
            )
            if (
                len(retrieval_query) + len(classification_context)
                <= MAX_KNOWLEDGE_QUERY_LENGTH
            ):
                retrieval_query += classification_context
        return subject, description, retrieval_query

    def _persist_draft(
        self,
        *,
        ticket_id: int,
        subject: str,
        description: str,
        response_text: str,
        answerable: bool,
        source_metadata: list[dict[str, object]],
        commit: bool,
    ) -> TicketResponseDraftGenerationResponse:
        try:
            current_ticket = self._db.scalar(
                select(Ticket)
                .where(Ticket.id == ticket_id)
                .execution_options(populate_existing=True)
                .with_for_update()
            )
            if current_ticket is None:
                self._rollback_or_raise()
                raise TicketNotFoundError("Ticket not found.")
            if (
                current_ticket.subject != subject
                or current_ticket.description != description
            ):
                self._rollback_or_raise()
                raise TicketContentChangedError(
                    "Ticket content changed while generating the response."
                )

            draft = TicketResponseDraft(
                ticket_id=ticket_id,
                response_text=response_text,
                status=TicketResponseDraftStatus.PENDING_APPROVAL,
                answerable=answerable,
                source_metadata=source_metadata,
            )
            self._db.add(draft)
            self._db.flush()
            self._db.refresh(draft)
            response = TicketResponseDraftGenerationResponse.model_validate(
                draft
            )
            if commit:
                self._db.commit()
            return response
        except (TicketNotFoundError, TicketContentChangedError):
            raise
        except (SQLAlchemyError, ValidationError) as error:
            self._raise_persistence_error("ticket_response_draft_create", error)

    def _transition_draft(
        self,
        ticket_id: int,
        draft_id: int,
        *,
        status: TicketResponseDraftStatus,
        timestamp_field: str,
        timestamp: datetime,
        rejection_reason: str | None,
        response_schema: type[
            TicketResponseDraftApprovalResponse
            | TicketResponseDraftRejectionResponse
        ],
    ) -> (
        TicketResponseDraftApprovalResponse
        | TicketResponseDraftRejectionResponse
    ):
        values: dict[str, object] = {
            "status": status,
            "approved_at": timestamp if timestamp_field == "approved_at" else None,
            "rejected_at": timestamp if timestamp_field == "rejected_at" else None,
            "rejection_reason": rejection_reason,
            "updated_at": timestamp,
        }
        try:
            result = self._db.execute(
                update(TicketResponseDraft)
                .where(
                    TicketResponseDraft.id == draft_id,
                    TicketResponseDraft.ticket_id == ticket_id,
                    TicketResponseDraft.status
                    == TicketResponseDraftStatus.PENDING_APPROVAL,
                )
                .values(**values)
                .execution_options(synchronize_session=False)
            )
            if result.rowcount != 1:
                self._rollback_or_raise()
                existing = self._db.scalar(
                    select(TicketResponseDraft).where(
                        TicketResponseDraft.id == draft_id,
                        TicketResponseDraft.ticket_id == ticket_id,
                    ).execution_options(populate_existing=True)
                )
                self._rollback_or_raise()
                if existing is None:
                    raise TicketResponseDraftNotFoundError(
                        "Response draft not found."
                    )
                raise TicketResponseDraftStateError(
                    "Only pending drafts can be approved or rejected."
                )

            draft = self._db.scalar(
                select(TicketResponseDraft).where(
                    TicketResponseDraft.id == draft_id,
                    TicketResponseDraft.ticket_id == ticket_id,
                ).execution_options(populate_existing=True)
            )
            if draft is None:
                self._rollback_or_raise()
                raise TicketResponseDraftNotFoundError(
                    "Response draft not found."
                )
            response = response_schema.model_validate(draft)
            self._db.commit()
            return response
        except (
            TicketResponseDraftNotFoundError,
            TicketResponseDraftStateError,
        ):
            raise
        except (SQLAlchemyError, ValidationError) as error:
            self._raise_persistence_error("ticket_response_draft_transition", error)

    def _require_ticket(self, ticket_id: int) -> Ticket:
        ticket = self._db.get(Ticket, ticket_id)
        if ticket is None:
            raise TicketNotFoundError("Ticket not found.")
        return ticket

    def _rollback_or_raise(self) -> None:
        try:
            self._db.rollback()
        except SQLAlchemyError as error:
            self._raise_persistence_error("ticket_response_rollback", error)

    def _raise_persistence_error(
        self,
        operation: str,
        error: Exception,
    ) -> None:
        logger.error(
            "operation=%s event=failed exception_class=%s",
            operation,
            type(error).__name__,
            extra={
                "operation": operation,
                "event": "failed",
                "exception_class": type(error).__name__,
            },
        )
        try:
            self._db.rollback()
        except SQLAlchemyError as rollback_error:
            logger.error(
                "operation=%s event=rollback_failed exception_class=%s",
                operation,
                type(rollback_error).__name__,
                extra={
                    "operation": operation,
                    "event": "rollback_failed",
                    "exception_class": type(rollback_error).__name__,
                },
            )
        raise TicketResponsePersistenceError(
            "Ticket response draft storage is unavailable."
        ) from None
