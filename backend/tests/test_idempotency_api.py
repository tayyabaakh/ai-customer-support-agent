from collections.abc import Iterator, Sequence
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from qdrant_client import models
from sqlalchemy import create_engine, event, func, select
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.dependencies.answer_generation import get_answer_generation_service
from app.dependencies.classification import get_classification_provider
from app.dependencies.database import get_db
from app.dependencies.embeddings import get_embedding_service
from app.dependencies.qdrant import get_qdrant_store
from app.main import app
from app.models import (
    Base,
    Customer,
    IdempotencyRecord,
    KnowledgeDocument,
    KnowledgeDocumentStatus,
    Ticket,
    TicketClassification,
    TicketResponseDraft,
    TicketSource,
)
from app.schemas.classification import (
    ClassificationResult,
    TicketCategory,
    TicketIntent,
    TicketSentiment,
    TicketUrgency,
)
from app.services.gemini_provider import ClassificationProviderError
from app.services.knowledge_base.answer_generation import GeneratedAnswer
from app.services.knowledge_base.embeddings import EmbeddingProviderError


def create_customer(
    session_factory: sessionmaker[Session],
    *,
    email: str = "website-customer@example.com",
) -> int:
    with session_factory() as session:
        customer = Customer(
            full_name="Website Customer",
            email=email,
        )
        session.add(customer)
        session.commit()
        return customer.id


def create_website_ticket(
    session_factory: sessionmaker[Session],
    *,
    ticket_number: str = "T-IDEMPOTENCY-1",
) -> int:
    with session_factory() as session:
        customer = Customer(
            full_name="Website Customer",
            email=f"{ticket_number.lower()}@example.com",
        )
        session.add(customer)
        session.flush()
        ticket = Ticket(
            ticket_number=ticket_number,
            customer_id=customer.id,
            subject="Website order question",
            description="The customer needs help with an order.",
            source=TicketSource.WEBSITE,
        )
        session.add(ticket)
        session.commit()
        return ticket.id


def ticket_create_payload(customer_id: int) -> dict[str, object]:
    return {
        "ticket_number": "T-IDEMPOTENCY-CREATE-1",
        "customer_id": customer_id,
        "subject": "Website order question",
        "description": "The customer needs help with an order.",
        "source": "website",
    }


def headers_for(
    integration_headers: dict[str, str],
    key: str | None,
) -> dict[str, str]:
    headers = dict(integration_headers)
    if key is not None:
        headers["Idempotency-Key"] = key
    return headers


class StubClassificationProvider:
    def __init__(self, *, error: Exception | None = None) -> None:
        self.error = error
        self.calls = 0

    async def classify(self, _customer_message: str) -> ClassificationResult:
        self.calls += 1
        if self.error is not None:
            raise self.error
        return ClassificationResult(
            intent=TicketIntent.GENERAL_INQUIRY,
            category=TicketCategory.GENERAL,
            sentiment=TicketSentiment.NEUTRAL,
            urgency=TicketUrgency.LOW,
            confidence=0.9,
            extracted_entities=[],
            reasoning_summary="General support request.",
            suggested_action="Review the request.",
        )


class NoEmbeddingService:
    async def embed_query(self, _query: str) -> list[float]:
        raise AssertionError("No active knowledge documents are configured.")


class NoQdrantStore:
    async def search_similar(
        self,
        _query_vector: Sequence[float],
        *,
        limit: int,
        query_filter: models.Filter | None = None,
    ) -> list[models.ScoredPoint]:
        raise AssertionError("No active knowledge documents are configured.")


class EmptyQdrantStore:
    async def search_similar(
        self,
        _query_vector: Sequence[float],
        *,
        limit: int,
        query_filter: models.Filter | None = None,
    ) -> list[models.ScoredPoint]:
        return []


class NoAnswerGenerator:
    async def generate_answer(self, _query, _passages) -> GeneratedAnswer:
        raise AssertionError("No active knowledge documents are configured.")


class ToggleEmbeddingService:
    def __init__(self) -> None:
        self.fail = True

    async def embed_query(self, _query: str) -> list[float]:
        if self.fail:
            raise EmbeddingProviderError("test embedding failure")
        return [0.0] * 768


def test_ticket_create_replays_same_resource_and_rejects_changed_payload(
    unauthenticated_client: TestClient,
    session_factory: sessionmaker[Session],
    integration_headers: dict[str, str],
) -> None:
    customer_id = create_customer(session_factory)
    payload = ticket_create_payload(customer_id)
    headers = headers_for(integration_headers, "submission-1:ticket")

    first = unauthenticated_client.post(
        "/api/v1/tickets",
        json=payload,
        headers=headers,
    )
    replay = unauthenticated_client.post(
        "/api/v1/tickets",
        json=payload,
        headers=headers,
    )
    changed_payload = {**payload, "subject": "Changed customer question"}
    conflict = unauthenticated_client.post(
        "/api/v1/tickets",
        json=changed_payload,
        headers=headers,
    )

    assert first.status_code == 201
    assert replay.status_code == 201
    assert replay.json() == first.json()
    assert conflict.status_code == 409
    assert "Changed customer question" not in conflict.text
    with session_factory() as session:
        assert session.scalar(select(func.count()).select_from(Ticket)) == 1
        record = session.scalar(select(IdempotencyRecord))
        assert record is not None
        assert record.key_hash != headers["Idempotency-Key"]
        assert record.request_hash != payload["description"]


def test_different_ticket_keys_create_separate_tickets(
    unauthenticated_client: TestClient,
    session_factory: sessionmaker[Session],
    integration_headers: dict[str, str],
) -> None:
    customer_id = create_customer(session_factory)
    payload = ticket_create_payload(customer_id)

    first = unauthenticated_client.post(
        "/api/v1/tickets",
        json=payload,
        headers=headers_for(integration_headers, "submission-2:ticket"),
    )
    second_payload = {**payload, "ticket_number": "T-IDEMPOTENCY-CREATE-2"}
    second = unauthenticated_client.post(
        "/api/v1/tickets",
        json=second_payload,
        headers=headers_for(integration_headers, "submission-3:ticket"),
    )

    assert first.status_code == 201
    assert second.status_code == 201
    assert first.json()["id"] != second.json()["id"]


def test_failed_ticket_creation_rolls_back_idempotency_record(
    unauthenticated_client: TestClient,
    session_factory: sessionmaker[Session],
    integration_headers: dict[str, str],
) -> None:
    customer_id = create_customer(session_factory)
    create_website_ticket(
        session_factory,
        ticket_number="T-IDEMPOTENCY-DUPLICATE",
    )
    headers = headers_for(integration_headers, "submission-failed:ticket")
    unknown_customer_payload = {
        **ticket_create_payload(customer_id),
        "customer_id": 999999,
    }
    duplicate_ticket_payload = {
        **ticket_create_payload(customer_id),
        "ticket_number": "T-IDEMPOTENCY-DUPLICATE",
    }

    missing_customer = unauthenticated_client.post(
        "/api/v1/tickets",
        json=unknown_customer_payload,
        headers=headers,
    )
    duplicate_ticket = unauthenticated_client.post(
        "/api/v1/tickets",
        json=duplicate_ticket_payload,
        headers=headers,
    )

    assert missing_customer.status_code == 404
    assert duplicate_ticket.status_code == 409
    with session_factory() as session:
        assert (
            session.scalar(select(func.count()).select_from(IdempotencyRecord))
            == 0
        )


@pytest.mark.parametrize(
    "key",
    [None, "", "   ", "a" * 129, "invalid/key"],
)
def test_integration_ticket_creation_requires_valid_idempotency_key(
    unauthenticated_client: TestClient,
    session_factory: sessionmaker[Session],
    integration_headers: dict[str, str],
    key: str | None,
) -> None:
    customer_id = create_customer(session_factory)
    response = unauthenticated_client.post(
        "/api/v1/tickets",
        json=ticket_create_payload(customer_id),
        headers=headers_for(integration_headers, key),
    )

    assert response.status_code == 422


def test_classification_retry_returns_existing_history_record(
    unauthenticated_client: TestClient,
    session_factory: sessionmaker[Session],
    integration_headers: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ticket_id = create_website_ticket(session_factory)
    provider = StubClassificationProvider()
    monkeypatch.setitem(
        app.dependency_overrides,
        get_classification_provider,
        lambda: provider,
    )
    headers = headers_for(integration_headers, "submission-4:classify")

    first = unauthenticated_client.post(
        f"/api/v1/tickets/{ticket_id}/classify",
        headers=headers,
    )
    replay = unauthenticated_client.post(
        f"/api/v1/tickets/{ticket_id}/classify",
        headers=headers,
    )

    assert first.status_code == 200
    assert replay.status_code == 200
    assert replay.json() == first.json()
    assert provider.calls == 1
    with session_factory() as session:
        assert (
            session.scalar(
                select(func.count()).select_from(TicketClassification)
            )
            == 1
        )


def test_failed_classification_leaves_no_idempotency_record_and_can_retry(
    unauthenticated_client: TestClient,
    session_factory: sessionmaker[Session],
    integration_headers: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ticket_id = create_website_ticket(session_factory)
    provider = StubClassificationProvider(
        error=ClassificationProviderError("test provider failure")
    )
    monkeypatch.setitem(
        app.dependency_overrides,
        get_classification_provider,
        lambda: provider,
    )
    headers = headers_for(integration_headers, "submission-5:classify")
    failed = unauthenticated_client.post(
        f"/api/v1/tickets/{ticket_id}/classify",
        headers=headers,
    )

    with session_factory() as session:
        assert (
            session.scalar(
                select(func.count()).select_from(IdempotencyRecord)
            )
            == 0
        )
    provider.error = None
    retry = unauthenticated_client.post(
        f"/api/v1/tickets/{ticket_id}/classify",
        headers=headers,
    )

    assert failed.status_code == 502
    assert retry.status_code == 200
    assert provider.calls == 2
    with session_factory() as session:
        assert (
            session.scalar(
                select(func.count()).select_from(TicketClassification)
            )
            == 1
        )


def test_same_key_is_scoped_by_operation_and_ticket_resource(
    unauthenticated_client: TestClient,
    session_factory: sessionmaker[Session],
    integration_headers: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    customer_id = create_customer(session_factory)
    ticket_payload = ticket_create_payload(customer_id)
    shared_key = "shared-operation-and-resource-key"
    created = unauthenticated_client.post(
        "/api/v1/tickets",
        json=ticket_payload,
        headers=headers_for(integration_headers, shared_key),
    )
    assert created.status_code == 201

    provider = StubClassificationProvider()
    monkeypatch.setitem(
        app.dependency_overrides,
        get_classification_provider,
        lambda: provider,
    )
    first_ticket_id = created.json()["id"]
    second_ticket_id = create_website_ticket(
        session_factory,
        ticket_number="T-IDEMPOTENCY-SCOPE-2",
    )
    first_classification = unauthenticated_client.post(
        f"/api/v1/tickets/{first_ticket_id}/classify",
        headers=headers_for(integration_headers, shared_key),
    )
    second_classification = unauthenticated_client.post(
        f"/api/v1/tickets/{second_ticket_id}/classify",
        headers=headers_for(integration_headers, shared_key),
    )

    assert first_classification.status_code == 200
    assert second_classification.status_code == 200
    assert first_classification.json()["id"] != second_classification.json()["id"]
    assert provider.calls == 2
    with session_factory() as session:
        assert (
            session.scalar(select(func.count()).select_from(IdempotencyRecord))
            == 3
        )


def test_draft_retry_does_not_create_another_draft(
    unauthenticated_client: TestClient,
    session_factory: sessionmaker[Session],
    integration_headers: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ticket_id = create_website_ticket(session_factory)
    monkeypatch.setitem(
        app.dependency_overrides,
        get_embedding_service,
        lambda: NoEmbeddingService(),
    )
    monkeypatch.setitem(
        app.dependency_overrides,
        get_qdrant_store,
        lambda: EmptyQdrantStore(),
    )
    monkeypatch.setitem(
        app.dependency_overrides,
        get_answer_generation_service,
        lambda: NoAnswerGenerator(),
    )
    headers = headers_for(integration_headers, "submission-6:draft")

    first = unauthenticated_client.post(
        f"/api/v1/tickets/{ticket_id}/draft-response",
        headers=headers,
    )
    replay = unauthenticated_client.post(
        f"/api/v1/tickets/{ticket_id}/draft-response",
        headers=headers,
    )

    assert first.status_code == 201
    assert replay.status_code == 201
    assert replay.json() == first.json()
    assert first.json()["status"] == "pending_approval"
    with session_factory() as session:
        assert (
            session.scalar(
                select(func.count()).select_from(TicketResponseDraft)
            )
            == 1
        )


def test_failed_draft_generation_leaves_no_record_and_can_retry(
    unauthenticated_client: TestClient,
    session_factory: sessionmaker[Session],
    integration_headers: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ticket_id = create_website_ticket(session_factory)
    embeddings = ToggleEmbeddingService()
    monkeypatch.setitem(
        app.dependency_overrides,
        get_embedding_service,
        lambda: embeddings,
    )
    monkeypatch.setitem(
        app.dependency_overrides,
        get_qdrant_store,
        lambda: EmptyQdrantStore(),
    )
    monkeypatch.setitem(
        app.dependency_overrides,
        get_answer_generation_service,
        lambda: NoAnswerGenerator(),
    )
    with session_factory() as session:
        session.add(
            KnowledgeDocument(
                document_name="Active test policy",
                original_filename="policy.txt",
                content_hash="a" * 64,
                file_type="txt",
                file_size=20,
                ingestion_status=KnowledgeDocumentStatus.COMPLETED,
                active_version=1,
            )
        )
        session.commit()

    headers = headers_for(integration_headers, "submission-7:draft")
    failed = unauthenticated_client.post(
        f"/api/v1/tickets/{ticket_id}/draft-response",
        headers=headers,
    )
    with session_factory() as session:
        assert (
            session.scalar(select(func.count()).select_from(IdempotencyRecord))
            == 0
        )

    embeddings.fail = False
    retry = unauthenticated_client.post(
        f"/api/v1/tickets/{ticket_id}/draft-response",
        headers=headers,
    )

    assert failed.status_code == 502
    assert retry.status_code == 201
    with session_factory() as session:
        assert (
            session.scalar(select(func.count()).select_from(TicketResponseDraft))
            == 1
        )
        assert (
            session.scalar(select(func.count()).select_from(IdempotencyRecord))
            == 1
        )


def test_concurrent_duplicate_ticket_requests_create_one_ticket(
    unauthenticated_client: TestClient,
    integration_headers: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    engine = create_sqlite_engine(tmp_path / "concurrent-idempotency.sqlite")
    Base.metadata.create_all(engine)
    concurrent_factory: sessionmaker[Session] = sessionmaker(
        bind=engine,
        autoflush=False,
    )
    customer_id = create_customer(concurrent_factory)

    def override_get_db() -> Iterator[Session]:
        with concurrent_factory() as session:
            yield session

    monkeypatch.setitem(app.dependency_overrides, get_db, override_get_db)
    payload = ticket_create_payload(customer_id)
    headers = headers_for(integration_headers, "submission-concurrent:ticket")

    def send_request():
        return unauthenticated_client.post(
            "/api/v1/tickets",
            json=payload,
            headers=headers,
        )

    try:
        with ThreadPoolExecutor(max_workers=2) as executor:
            responses = list(executor.map(lambda _index: send_request(), range(2)))

        assert [response.status_code for response in responses] == [201, 201]
        assert responses[0].json()["id"] == responses[1].json()["id"]
        with concurrent_factory() as session:
            assert session.scalar(select(func.count()).select_from(Ticket)) == 1
            assert (
                session.scalar(
                    select(func.count()).select_from(IdempotencyRecord)
                )
                == 1
            )
    finally:
        engine.dispose()


def create_sqlite_engine(path: Path) -> Engine:
    engine = create_engine(
        f"sqlite+pysqlite:///{path}",
        connect_args={"check_same_thread": False, "timeout": 30},
    )

    @event.listens_for(engine, "connect")
    def enable_foreign_keys(connection, _record) -> None:
        cursor = connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    return engine
