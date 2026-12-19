import asyncio
import hashlib
from concurrent.futures import ThreadPoolExecutor
from collections.abc import Sequence
from threading import Barrier

import pytest
from qdrant_client import models
from sqlalchemy import create_engine, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from app.models import (
    Customer,
    KnowledgeDocument,
    KnowledgeDocumentStatus,
    Ticket,
    TicketClassification,
    TicketPriority,
    TicketResponseDraft,
    TicketResponseDraftStatus,
    Base,
)
from app.schemas.knowledge_search import KnowledgeSearchResult
from app.services.knowledge_base.answer_generation import (
    AnswerGenerationProviderError,
    GeneratedAnswer,
)
from app.services.ticket_response_service import (
    TicketContentChangedError,
    TicketNotFoundError,
    TicketResponsePersistenceError,
    TicketResponseDraftStateError,
    TicketResponseService,
)


REFUND_POLICY = "Customers can request a refund within 14 days of purchase."


class FakeEmbeddingService:
    def __init__(self) -> None:
        self.queries: list[str] = []
        self.error: Exception | None = None

    async def embed_query(self, query: str) -> list[float]:
        self.queries.append(query)
        if self.error is not None:
            raise self.error
        return [1.0] + [0.0] * 767


class FakeQdrantStore:
    def __init__(self) -> None:
        self.points: list[models.ScoredPoint] = []
        self.error: Exception | None = None
        self.calls: list[dict[str, object]] = []

    async def search_similar(
        self,
        query_vector: Sequence[float],
        *,
        limit: int,
        query_filter: models.Filter | None = None,
    ) -> list[models.ScoredPoint]:
        self.calls.append(
            {
                "query_vector": list(query_vector),
                "limit": limit,
                "query_filter": query_filter,
            }
        )
        if self.error is not None:
            raise self.error
        return self.points[:limit]


class FakeAnswerGenerator:
    def __init__(self) -> None:
        self.calls: list[dict[str, object]] = []
        self.answer = GeneratedAnswer(
            answerable=True,
            answer="Customers can request a refund within 14 days of purchase.",
        )
        self.error: Exception | None = None
        self.on_generate = None

    async def generate_answer(
        self,
        query: str,
        passages: Sequence[KnowledgeSearchResult],
    ) -> GeneratedAnswer:
        self.calls.append({"query": query, "passages": list(passages)})
        if self.on_generate is not None:
            self.on_generate()
        if self.error is not None:
            raise self.error
        return self.answer


def create_ticket(
    session_factory: sessionmaker[Session],
    *,
    ticket_number: str = "T-RESPONSE-1",
    subject: str = "Refund request",
    description: str = "The customer asks whether their purchase can be refunded.",
) -> int:
    with session_factory() as session:
        customer = Customer(
            full_name="Morgan Customer",
            email=f"{ticket_number.lower()}@example.com",
        )
        session.add(customer)
        session.flush()
        ticket = Ticket(
            ticket_number=ticket_number,
            customer_id=customer.id,
            subject=subject,
            description=description,
        )
        session.add(ticket)
        session.commit()
        return ticket.id


def create_knowledge_document(
    session_factory: sessionmaker[Session],
    *,
    name: str = "Refund policy",
) -> int:
    with session_factory() as session:
        document = KnowledgeDocument(
            document_name=name,
            original_filename="refund-policy.pdf",
            content_hash=hashlib.sha256(name.encode()).hexdigest(),
            file_type="pdf",
            file_size=128,
            ingestion_status=KnowledgeDocumentStatus.COMPLETED,
            active_version=1,
        )
        session.add(document)
        session.commit()
        return document.id


def create_classification(
    session_factory: sessionmaker[Session],
    ticket_id: int,
    *,
    intent: str,
    category: str,
) -> None:
    with session_factory() as session:
        session.add(
            TicketClassification(
                ticket_id=ticket_id,
                intent=intent,
                category=category,
                sentiment="neutral",
                urgency="low",
                priority=TicketPriority.LOW,
                confidence=0.8,
                extracted_entities=[],
                reasoning_summary="Existing classification summary.",
                suggested_action="Review the request.",
                model_name="test-model",
                prompt_version="v1",
            )
        )
        session.commit()


def make_point(
    document_id: int,
    *,
    text: str = REFUND_POLICY,
) -> models.ScoredPoint:
    return models.ScoredPoint(
        id=f"{document_id}-1-0",
        version=1,
        score=0.94,
        payload={
            "document_id": document_id,
            "version": 1,
            "chunk_index": 0,
            "document_name": "untrusted point name",
            "original_filename": "untrusted.txt",
            "text": text,
            "page_number": 2,
            "source_metadata": {
                "page_numbers": [2],
                "sources": [{"source_type": "pdf_page", "block_index": 0}],
            },
        },
    )


def build_service(
    session: Session,
    embeddings: FakeEmbeddingService | None = None,
    qdrant: FakeQdrantStore | None = None,
    answer_generator: FakeAnswerGenerator | None = None,
) -> TicketResponseService:
    return TicketResponseService(
        session,
        embeddings or FakeEmbeddingService(),
        qdrant or FakeQdrantStore(),
        answer_generator or FakeAnswerGenerator(),
    )


def test_ticket_draft_uses_ticket_issue_latest_classification_and_rag_sources(
    session_factory: sessionmaker[Session],
) -> None:
    ticket_id = create_ticket(session_factory)
    document_id = create_knowledge_document(session_factory)
    create_classification(
        session_factory,
        ticket_id,
        intent="general_inquiry",
        category="general",
    )
    create_classification(
        session_factory,
        ticket_id,
        intent="refund_request",
        category="billing",
    )
    embeddings = FakeEmbeddingService()
    qdrant = FakeQdrantStore()
    qdrant.points = [make_point(document_id)]
    answer_generator = FakeAnswerGenerator()

    with session_factory() as session:
        draft = asyncio.run(
            build_service(session, embeddings, qdrant, answer_generator)
            .generate_draft(ticket_id)
        )

    issue = (
        "Subject: Refund request\n\n"
        "Description: The customer asks whether their purchase can be refunded."
    )
    assert embeddings.queries[0].startswith(issue)
    assert "intent=refund_request" in embeddings.queries[0]
    assert "category=billing" in embeddings.queries[0]
    assert answer_generator.calls[0]["query"] == issue
    assert answer_generator.calls[0]["passages"][0].text == REFUND_POLICY
    assert draft.ticket_id == ticket_id
    assert draft.response_text == answer_generator.answer.answer
    assert draft.status is TicketResponseDraftStatus.PENDING_APPROVAL
    assert draft.answerable is True
    assert draft.sources[0].document_id == document_id
    assert draft.sources[0].document_name == "Refund policy"
    assert draft.sources[0].original_filename == "refund-policy.pdf"
    assert draft.sources[0].chunk_index == 0
    assert draft.sources[0].page_numbers == [2]
    assert draft.generated_at is not None
    assert draft.approved_at is None
    assert draft.rejected_at is None

    with session_factory() as session:
        persisted = session.scalar(
            select(TicketResponseDraft).where(
                TicketResponseDraft.ticket_id == ticket_id
            )
        )
        assert persisted is not None
        assert persisted.response_text == draft.response_text
        assert persisted.source_metadata[0]["document_id"] == document_id


def test_insufficient_knowledge_persists_abstention_without_generation(
    session_factory: sessionmaker[Session],
) -> None:
    ticket_id = create_ticket(session_factory)
    create_knowledge_document(session_factory)
    embeddings = FakeEmbeddingService()
    qdrant = FakeQdrantStore()
    answer_generator = FakeAnswerGenerator()

    with session_factory() as session:
        draft = asyncio.run(
            build_service(session, embeddings, qdrant, answer_generator)
            .generate_draft(ticket_id)
        )

    assert draft.answerable is False
    assert "sufficiently clear information" in draft.response_text
    assert draft.sources == []
    assert answer_generator.calls == []


def test_no_active_knowledge_persists_abstention_without_embedding_call(
    session_factory: sessionmaker[Session],
) -> None:
    ticket_id = create_ticket(session_factory)
    embeddings = FakeEmbeddingService()
    qdrant = FakeQdrantStore()
    answer_generator = FakeAnswerGenerator()

    with session_factory() as session:
        draft = asyncio.run(
            build_service(session, embeddings, qdrant, answer_generator)
            .generate_draft(ticket_id)
        )

    assert draft.answerable is False
    assert embeddings.queries == []
    assert qdrant.calls == []
    assert answer_generator.calls == []


def test_missing_ticket_is_rejected_without_persisting_draft(
    session_factory: sessionmaker[Session],
) -> None:
    with session_factory() as session:
        with pytest.raises(TicketNotFoundError):
            asyncio.run(
                build_service(session).generate_draft(999)
            )

    with session_factory() as session:
        assert session.scalar(select(TicketResponseDraft)) is None


def test_generation_failure_does_not_create_a_draft(
    session_factory: sessionmaker[Session],
) -> None:
    ticket_id = create_ticket(session_factory)
    document_id = create_knowledge_document(session_factory)
    qdrant = FakeQdrantStore()
    qdrant.points = [make_point(document_id)]
    answer_generator = FakeAnswerGenerator()
    answer_generator.error = AnswerGenerationProviderError(
        "provider unavailable"
    )

    with session_factory() as session:
        with pytest.raises(AnswerGenerationProviderError):
            asyncio.run(
                build_service(
                    session,
                    FakeEmbeddingService(),
                    qdrant,
                    answer_generator,
                ).generate_draft(ticket_id)
            )

    with session_factory() as session:
        assert session.scalar(select(TicketResponseDraft)) is None


def test_database_commit_failure_does_not_leave_a_persisted_draft(
    session_factory: sessionmaker[Session],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ticket_id = create_ticket(session_factory)
    document_id = create_knowledge_document(session_factory)
    qdrant = FakeQdrantStore()
    qdrant.points = [make_point(document_id)]

    with session_factory() as session:
        def fail_commit() -> None:
            raise SQLAlchemyError("database secret")

        monkeypatch.setattr(session, "commit", fail_commit)
        with pytest.raises(TicketResponsePersistenceError):
            asyncio.run(
                build_service(
                    session,
                    FakeEmbeddingService(),
                    qdrant,
                    FakeAnswerGenerator(),
                ).generate_draft(ticket_id)
            )

    with session_factory() as session:
        assert session.scalar(select(TicketResponseDraft)) is None


def test_ticket_change_during_generation_prevents_stale_draft(
    session_factory: sessionmaker[Session],
) -> None:
    ticket_id = create_ticket(session_factory)
    document_id = create_knowledge_document(session_factory)
    qdrant = FakeQdrantStore()
    qdrant.points = [make_point(document_id)]
    answer_generator = FakeAnswerGenerator()

    def change_ticket() -> None:
        with session_factory() as concurrent_session:
            ticket = concurrent_session.get(Ticket, ticket_id)
            assert ticket is not None
            ticket.description = "The customer changed the issue."
            concurrent_session.commit()

    answer_generator.on_generate = change_ticket
    with session_factory() as session:
        with pytest.raises(TicketContentChangedError):
            asyncio.run(
                build_service(
                    session,
                    FakeEmbeddingService(),
                    qdrant,
                    answer_generator,
                ).generate_draft(ticket_id)
            )

    with session_factory() as session:
        assert session.scalar(select(TicketResponseDraft)) is None


def test_concurrent_approval_and_rejection_allow_only_one_transition(
    tmp_path,
) -> None:
    engine = create_engine(
        f"sqlite+pysqlite:///{tmp_path / 'draft-transition-race.db'}",
        connect_args={"timeout": 10},
    )
    Base.metadata.create_all(engine)
    test_session_factory = sessionmaker(bind=engine, autoflush=False)
    with test_session_factory() as session:
        customer = Customer(
            full_name="Concurrent Draft Customer",
            email="concurrent-draft@example.com",
        )
        session.add(customer)
        session.flush()
        ticket = Ticket(
            ticket_number="T-DRAFT-RACE",
            customer_id=customer.id,
            subject="Race test",
            description="Competing approval and rejection requests.",
        )
        session.add(ticket)
        session.flush()
        draft = TicketResponseDraft(
            ticket_id=ticket.id,
            response_text="Concurrent review candidate.",
            status=TicketResponseDraftStatus.PENDING_APPROVAL,
            answerable=False,
            source_metadata=[],
        )
        session.add(draft)
        session.commit()
        ticket_id = ticket.id
        draft_id = draft.id

    start = Barrier(2)

    def transition(action: str) -> str:
        with test_session_factory() as session:
            start.wait(timeout=5)
            service = TicketResponseService(session)
            try:
                if action == "approve":
                    service.approve_draft(ticket_id, draft_id)
                else:
                    service.reject_draft(
                        ticket_id,
                        draft_id,
                        reason="Concurrent reviewer decision.",
                    )
                return action
            except TicketResponseDraftStateError:
                return "conflict"

    try:
        with ThreadPoolExecutor(max_workers=2) as executor:
            outcomes = list(executor.map(transition, ["approve", "reject"]))

        assert sorted(outcomes).count("conflict") == 1
        assert sum(outcome in {"approve", "reject"} for outcome in outcomes) == 1
        with test_session_factory() as session:
            saved = session.get(TicketResponseDraft, draft_id)
            assert saved is not None
            assert saved.status in {
                TicketResponseDraftStatus.APPROVED,
                TicketResponseDraftStatus.REJECTED,
            }
            assert (saved.approved_at is not None) != (saved.rejected_at is not None)
    finally:
        Base.metadata.drop_all(engine)
        engine.dispose()
