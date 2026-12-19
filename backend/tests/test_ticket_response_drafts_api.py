import hashlib
from collections.abc import Sequence

import pytest
from fastapi.testclient import TestClient
from qdrant_client import models
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import settings
from app.dependencies.answer_generation import get_answer_generation_service
from app.dependencies.database import get_db
from app.dependencies.embeddings import get_embedding_service
from app.dependencies.qdrant import get_qdrant_store
from app.main import app
from app.models import (
    Customer,
    KnowledgeDocument,
    KnowledgeDocumentStatus,
    Ticket,
    TicketResponseDraft,
    TicketResponseDraftStatus,
    TicketStatus,
)
from app.services.knowledge_base.answer_generation import (
    AnswerGenerationProviderError,
    AnswerGenerationTimeoutError,
    GeneratedAnswer,
)
from app.services.knowledge_base.embeddings import EmbeddingProviderError
from app.services.knowledge_base.qdrant_store import QdrantStoreError

POLICY_TEXT = "Customers can request a refund within 14 days of purchase."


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
        self.calls = 0

    async def search_similar(
        self,
        query_vector: Sequence[float],
        *,
        limit: int,
        query_filter: models.Filter | None = None,
    ) -> list[models.ScoredPoint]:
        self.calls += 1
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

    async def generate_answer(self, query, passages):
        self.calls.append({"query": query, "passages": list(passages)})
        if self.error is not None:
            raise self.error
        return self.answer


@pytest.fixture
def draft_services(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> tuple[FakeEmbeddingService, FakeQdrantStore, FakeAnswerGenerator]:
    monkeypatch.setattr(settings, "environment", "development")
    embeddings = FakeEmbeddingService()
    qdrant = FakeQdrantStore()
    answer_generator = FakeAnswerGenerator()

    async def override_embeddings() -> FakeEmbeddingService:
        return embeddings

    async def override_qdrant() -> FakeQdrantStore:
        return qdrant

    async def override_answer_generator() -> FakeAnswerGenerator:
        return answer_generator

    monkeypatch.setitem(
        app.dependency_overrides,
        get_embedding_service,
        override_embeddings,
    )
    monkeypatch.setitem(
        app.dependency_overrides,
        get_qdrant_store,
        override_qdrant,
    )
    monkeypatch.setitem(
        app.dependency_overrides,
        get_answer_generation_service,
        override_answer_generator,
    )
    return embeddings, qdrant, answer_generator


def create_ticket(
    session_factory: sessionmaker[Session],
    *,
    ticket_number: str = "T-API-DRAFT-1",
) -> int:
    with session_factory() as session:
        customer = Customer(
            full_name="Alex Customer",
            email=f"{ticket_number.lower()}@example.com",
        )
        session.add(customer)
        session.flush()
        ticket = Ticket(
            ticket_number=ticket_number,
            customer_id=customer.id,
            subject="Refund question",
            description="The customer asks if a recent purchase is refundable.",
        )
        session.add(ticket)
        session.commit()
        return ticket.id


def create_knowledge_document(
    session_factory: sessionmaker[Session],
) -> int:
    with session_factory() as session:
        document = KnowledgeDocument(
            document_name="Refund policy",
            original_filename="refund-policy.pdf",
            content_hash=hashlib.sha256(b"refund-policy-api").hexdigest(),
            file_type="pdf",
            file_size=128,
            ingestion_status=KnowledgeDocumentStatus.COMPLETED,
            active_version=1,
        )
        session.add(document)
        session.commit()
        return document.id


def add_policy_point(
    qdrant: FakeQdrantStore,
    document_id: int,
) -> None:
    qdrant.points = [
        models.ScoredPoint(
            id=f"{document_id}-1-0",
            version=1,
            score=0.94,
            payload={
                "document_id": document_id,
                "version": 1,
                "chunk_index": 0,
                "document_name": "untrusted point name",
                "original_filename": "untrusted.txt",
                "text": POLICY_TEXT,
                "page_number": 2,
                "source_metadata": {
                    "page_numbers": [2],
                    "sources": [{"source_type": "pdf_page", "block_index": 0}],
                },
            },
        )
    ]


def create_draft(
    session_factory: sessionmaker[Session],
    ticket_id: int,
    *,
    status: TicketResponseDraftStatus = TicketResponseDraftStatus.PENDING_APPROVAL,
    rejection_reason: str | None = None,
) -> int:
    with session_factory() as session:
        draft = TicketResponseDraft(
            ticket_id=ticket_id,
            response_text="A saved response draft.",
            status=status,
            answerable=True,
            source_metadata=[],
            approved_at=None,
            rejected_at=None,
            rejection_reason=rejection_reason,
        )
        if status is TicketResponseDraftStatus.APPROVED:
            from datetime import datetime, timezone

            draft.approved_at = datetime.now(timezone.utc)
        elif status is TicketResponseDraftStatus.REJECTED:
            from datetime import datetime, timezone

            draft.rejected_at = datetime.now(timezone.utc)
        session.add(draft)
        session.commit()
        return draft.id


def test_generate_endpoint_persists_a_pending_grounded_draft(
    client: TestClient,
    session_factory: sessionmaker[Session],
    draft_services: tuple[
        FakeEmbeddingService,
        FakeQdrantStore,
        FakeAnswerGenerator,
    ],
) -> None:
    ticket_id = create_ticket(session_factory)
    document_id = create_knowledge_document(session_factory)
    _, qdrant, answer_generator = draft_services
    add_policy_point(qdrant, document_id)

    response = client.post(
        f"/api/v1/tickets/{ticket_id}/draft-response",
    )

    assert response.status_code == 201
    body = response.json()
    assert body["ticket_id"] == ticket_id
    assert body["response_text"] == answer_generator.answer.answer
    assert body["status"] == "pending_approval"
    assert body["answerable"] is True
    assert body["sources"][0]["document_id"] == document_id
    assert body["sources"][0]["document_name"] == "Refund policy"
    assert body["sources"][0]["original_filename"] == "refund-policy.pdf"
    assert body["sources"][0]["page_numbers"] == [2]
    assert body["generated_at"]
    assert body["approved_at"] is None
    assert body["rejected_at"] is None
    assert answer_generator.calls[0]["query"].startswith("Subject: Refund question")

    with session_factory() as session:
        persisted = session.get(TicketResponseDraft, body["id"])
        assert persisted is not None
        assert persisted.status is TicketResponseDraftStatus.PENDING_APPROVAL


def test_missing_ticket_returns_not_found(
    client: TestClient,
    draft_services,
) -> None:
    response = client.post("/api/v1/tickets/999/draft-response")

    assert response.status_code == 404
    assert response.json()["detail"] == "Ticket not found."


def test_draft_routes_are_available_outside_development_for_staff(
    client: TestClient,
    session_factory: sessionmaker[Session],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ticket_id = create_ticket(session_factory)
    monkeypatch.setattr(settings, "environment", "production")

    response = client.get(f"/api/v1/tickets/{ticket_id}/drafts")

    assert response.status_code == 200
    assert response.json()["items"] == []


def test_no_knowledge_persists_insufficient_draft_without_generation(
    client: TestClient,
    session_factory: sessionmaker[Session],
    draft_services: tuple[
        FakeEmbeddingService,
        FakeQdrantStore,
        FakeAnswerGenerator,
    ],
) -> None:
    ticket_id = create_ticket(session_factory)
    create_knowledge_document(session_factory)
    _, qdrant, answer_generator = draft_services

    response = client.post(
        f"/api/v1/tickets/{ticket_id}/draft-response",
    )

    assert response.status_code == 201
    assert response.json()["answerable"] is False
    assert response.json()["sources"] == []
    assert "sufficiently clear information" in response.json()["response_text"]
    assert qdrant.calls == 1
    assert answer_generator.calls == []


def test_draft_history_and_pagination(
    client: TestClient,
    session_factory: sessionmaker[Session],
    draft_services,
) -> None:
    ticket_id = create_ticket(session_factory)
    first_id = create_draft(session_factory, ticket_id)
    second_id = create_draft(session_factory, ticket_id)

    response = client.get(
        f"/api/v1/tickets/{ticket_id}/drafts?limit=1&offset=0"
    )

    assert response.status_code == 200
    body = response.json()
    assert body["total"] == 2
    assert body["limit"] == 1
    assert body["offset"] == 0
    assert len(body["items"]) == 1
    assert body["items"][0]["id"] == max(first_id, second_id)

    next_page = client.get(
        f"/api/v1/tickets/{ticket_id}/drafts?limit=1&offset=1"
    )
    assert next_page.status_code == 200
    assert next_page.json()["items"][0]["id"] == min(first_id, second_id)


def test_generating_again_preserves_previous_draft_history(
    client: TestClient,
    session_factory: sessionmaker[Session],
    draft_services: tuple[
        FakeEmbeddingService,
        FakeQdrantStore,
        FakeAnswerGenerator,
    ],
) -> None:
    ticket_id = create_ticket(session_factory)
    document_id = create_knowledge_document(session_factory)
    add_policy_point(draft_services[1], document_id)

    first = client.post(f"/api/v1/tickets/{ticket_id}/draft-response")
    second = client.post(f"/api/v1/tickets/{ticket_id}/draft-response")
    history = client.get(f"/api/v1/tickets/{ticket_id}/drafts")

    assert first.status_code == second.status_code == 201
    assert first.json()["id"] != second.json()["id"]
    assert history.status_code == 200
    assert history.json()["total"] == 2
    assert {item["id"] for item in history.json()["items"]} == {
        first.json()["id"],
        second.json()["id"],
    }


def test_draft_detail_is_scoped_to_ticket(
    client: TestClient,
    session_factory: sessionmaker[Session],
    draft_services,
) -> None:
    ticket_id = create_ticket(session_factory)
    other_ticket_id = create_ticket(
        session_factory,
        ticket_number="T-API-DRAFT-OTHER",
    )
    draft_id = create_draft(session_factory, ticket_id)

    own_response = client.get(
        f"/api/v1/tickets/{ticket_id}/drafts/{draft_id}"
    )
    other_response = client.get(
        f"/api/v1/tickets/{other_ticket_id}/drafts/{draft_id}"
    )

    assert own_response.status_code == 200
    assert own_response.json()["id"] == draft_id
    assert other_response.status_code == 404
    assert other_response.json()["detail"] == "Response draft not found."


def test_approval_is_one_way_and_never_sends_customer_message(
    client: TestClient,
    session_factory: sessionmaker[Session],
    draft_services,
) -> None:
    ticket_id = create_ticket(session_factory)
    draft_id = create_draft(session_factory, ticket_id)
    generator_call_count = len(draft_services[2].calls)

    response = client.post(
        f"/api/v1/tickets/{ticket_id}/drafts/{draft_id}/approve",
        json={},
    )

    assert response.status_code == 200
    assert response.json()["status"] == "approved"
    assert response.json()["approved_at"] is not None
    assert response.json()["rejected_at"] is None
    assert len(draft_services[2].calls) == generator_call_count
    with session_factory() as session:
        ticket = session.get(Ticket, ticket_id)
        assert ticket is not None
        assert ticket.status is TicketStatus.OPEN
    assert client.post(
        f"/api/v1/tickets/{ticket_id}/drafts/{draft_id}/approve",
        json={},
    ).status_code == 409
    assert client.post(
        f"/api/v1/tickets/{ticket_id}/drafts/{draft_id}/reject",
        json={"reason": "No longer needed."},
    ).status_code == 409


def test_rejection_is_one_way_and_stores_reason(
    client: TestClient,
    session_factory: sessionmaker[Session],
    draft_services,
) -> None:
    ticket_id = create_ticket(session_factory)
    draft_id = create_draft(session_factory, ticket_id)

    response = client.post(
        f"/api/v1/tickets/{ticket_id}/drafts/{draft_id}/reject",
        json={"reason": "Please include the warranty details."},
    )

    assert response.status_code == 200
    assert response.json()["status"] == "rejected"
    assert response.json()["rejected_at"] is not None
    assert response.json()["approved_at"] is None
    assert response.json()["rejection_reason"] == (
        "Please include the warranty details."
    )
    assert client.post(
        f"/api/v1/tickets/{ticket_id}/drafts/{draft_id}/reject",
        json={},
    ).status_code == 409
    assert client.post(
        f"/api/v1/tickets/{ticket_id}/drafts/{draft_id}/approve",
        json={},
    ).status_code == 409


def test_rejection_reason_is_optional(
    client: TestClient,
    session_factory: sessionmaker[Session],
    draft_services,
) -> None:
    ticket_id = create_ticket(session_factory)
    draft_id = create_draft(session_factory, ticket_id)

    response = client.post(
        f"/api/v1/tickets/{ticket_id}/drafts/{draft_id}/reject",
        json={},
    )

    assert response.status_code == 200
    assert response.json()["status"] == "rejected"
    assert response.json()["rejection_reason"] is None


@pytest.mark.parametrize(
    "reason",
    ["   ", "x" * 1001],
)
def test_invalid_rejection_reason_is_rejected(
    client: TestClient,
    session_factory: sessionmaker[Session],
    draft_services,
    reason: str,
) -> None:
    ticket_id = create_ticket(session_factory)
    draft_id = create_draft(session_factory, ticket_id)

    response = client.post(
        f"/api/v1/tickets/{ticket_id}/drafts/{draft_id}/reject",
        json={"reason": reason},
    )

    assert response.status_code == 422


@pytest.mark.parametrize(
    ("error", "expected_status", "expected_detail"),
    [
        (
            AnswerGenerationProviderError("gemini-secret"),
            502,
            "AI response drafting is unavailable.",
        ),
        (
            AnswerGenerationTimeoutError("gemini timeout secret"),
            504,
            "AI response drafting timed out.",
        ),
        (
            EmbeddingProviderError("embedding-secret"),
            502,
            "Knowledge query embedding is unavailable.",
        ),
        (
            QdrantStoreError("qdrant-secret"),
            503,
            "Knowledge search is unavailable.",
        ),
    ],
)
def test_ai_and_qdrant_failures_do_not_persist_drafts(
    client: TestClient,
    session_factory: sessionmaker[Session],
    draft_services: tuple[
        FakeEmbeddingService,
        FakeQdrantStore,
        FakeAnswerGenerator,
    ],
    error: Exception,
    expected_status: int,
    expected_detail: str,
) -> None:
    ticket_id = create_ticket(session_factory)
    document_id = create_knowledge_document(session_factory)
    embeddings, qdrant, answer_generator = draft_services
    add_policy_point(qdrant, document_id)
    if isinstance(error, QdrantStoreError):
        qdrant.error = error
    elif isinstance(error, EmbeddingProviderError):
        embeddings.error = error
    else:
        answer_generator.error = error

    response = client.post(
        f"/api/v1/tickets/{ticket_id}/draft-response",
    )

    assert response.status_code == expected_status
    assert response.json()["detail"] == expected_detail
    assert "secret" not in response.text
    with session_factory() as session:
        assert session.scalar(select(TicketResponseDraft)) is None


def test_database_commit_failure_returns_safe_error_and_rolls_back(
    client: TestClient,
    session_factory: sessionmaker[Session],
    draft_services,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ticket_id = create_ticket(session_factory)
    document_id = create_knowledge_document(session_factory)
    add_policy_point(draft_services[1], document_id)
    original_override = app.dependency_overrides.get(get_db)

    def failing_db():
        with session_factory() as session:
            def fail_commit() -> None:
                raise SQLAlchemyError("database-secret")

            monkeypatch.setattr(session, "commit", fail_commit)
            yield session

    app.dependency_overrides[get_db] = failing_db
    try:
        response = client.post(
            f"/api/v1/tickets/{ticket_id}/draft-response",
        )
    finally:
        if original_override is None:
            app.dependency_overrides.pop(get_db, None)
        else:
            app.dependency_overrides[get_db] = original_override

    assert response.status_code == 503
    assert "database-secret" not in response.text
    with session_factory() as session:
        assert session.scalar(select(TicketResponseDraft)) is None
