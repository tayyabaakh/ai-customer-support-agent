import asyncio
from collections.abc import Callable
from datetime import datetime, timezone
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from app.dependencies import classification as classification_dependency
from app.dependencies.classification import get_classification_provider
from app.dependencies.database import get_db
from app.main import app
from app.models import (
    Customer,
    Ticket,
    TicketClassification,
    TicketPriority,
    TicketStatus,
)
from app.schemas.classification import (
    ClassificationResult,
    ExtractedEntity,
    TicketCategory,
    TicketIntent,
    TicketSentiment,
    TicketUrgency,
)
from app.schemas.ticket_classification import TicketClassificationResponse
from app.services.gemini_provider import (
    ClassificationBlockedError,
    ClassificationProviderError,
    ClassificationResponseError,
    ClassificationTimeoutError,
)


def classification_result(
    urgency: TicketUrgency = TicketUrgency.HIGH,
) -> ClassificationResult:
    return ClassificationResult(
        intent=TicketIntent.COMPLAINT,
        category=TicketCategory.PRODUCT,
        sentiment=TicketSentiment.NEGATIVE,
        urgency=urgency,
        confidence=0.87,
        extracted_entities=[
            ExtractedEntity(name="product", value="Widget"),
            ExtractedEntity(name="order_id", value="ORD-42"),
        ],
        reasoning_summary="The customer reports a product issue.",
        suggested_action="Review the order and troubleshoot the product.",
    )


class StubClassificationProvider:
    def __init__(
        self,
        results: list[ClassificationResult] | None = None,
        error: Exception | None = None,
        on_classify: Callable[[], None] | None = None,
    ) -> None:
        self.results = results or [classification_result()]
        self.error = error
        self.on_classify = on_classify
        self.calls: list[str] = []

    async def classify(self, customer_message: str) -> ClassificationResult:
        self.calls.append(customer_message)
        if self.on_classify is not None:
            self.on_classify()
        if self.error is not None:
            raise self.error
        return self.results[min(len(self.calls) - 1, len(self.results) - 1)]


@pytest.fixture
def classification_client(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> tuple[TestClient, StubClassificationProvider]:
    provider = StubClassificationProvider()
    monkeypatch.setitem(
        app.dependency_overrides,
        get_classification_provider,
        lambda: provider,
    )
    return client, provider


def create_ticket(
    session_factory: sessionmaker[Session],
    *,
    status: TicketStatus = TicketStatus.OPEN,
    priority: TicketPriority = TicketPriority.MEDIUM,
) -> int:
    with session_factory() as session:
        customer = Customer(
            full_name="Taylor Customer",
            email="taylor@example.com",
        )
        session.add(customer)
        session.flush()
        ticket = Ticket(
            ticket_number="T-CLASSIFY-1",
            customer_id=customer.id,
            subject="Damaged product",
            description="The widget arrived damaged.",
            status=status,
            priority=priority,
        )
        session.add(ticket)
        session.commit()
        return ticket.id


def load_ticket_state(
    session_factory: sessionmaker[Session],
    ticket_id: int,
) -> tuple[Ticket, list[TicketClassification]]:
    with session_factory() as session:
        ticket = session.get(Ticket, ticket_id)
        assert ticket is not None
        classifications = (
            session.query(TicketClassification)
            .filter(TicketClassification.ticket_id == ticket_id)
            .order_by(TicketClassification.id)
            .all()
        )
        session.expunge(ticket)
        for item in classifications:
            session.expunge(item)
        return ticket, classifications


def create_classification(
    session_factory: sessionmaker[Session],
    ticket_id: int,
    created_at: datetime,
) -> int:
    with session_factory() as session:
        classification = TicketClassification(
            ticket_id=ticket_id,
            intent=TicketIntent.COMPLAINT.value,
            category=TicketCategory.PRODUCT.value,
            sentiment=TicketSentiment.NEGATIVE.value,
            urgency=TicketUrgency.HIGH.value,
            priority=TicketPriority.HIGH,
            confidence=0.87,
            extracted_entities=[{"name": "order_id", "value": "ORD-42"}],
            reasoning_summary="The customer reports a product issue.",
            suggested_action="Review the order.",
            model_name="gemini-test",
            prompt_version="v1",
            created_at=created_at,
        )
        session.add(classification)
        session.commit()
        return classification.id


def classification_rows(
    session_factory: sessionmaker[Session],
    ticket_id: int,
) -> list[tuple[object, ...]]:
    with session_factory() as session:
        rows = (
            session.query(TicketClassification)
            .filter(TicketClassification.ticket_id == ticket_id)
            .order_by(TicketClassification.id)
            .all()
        )
        return [
            (
                row.id,
                row.ticket_id,
                row.intent,
                row.category,
                row.sentiment,
                row.urgency,
                row.priority,
                row.confidence,
                row.extracted_entities,
                row.reasoning_summary,
                row.suggested_action,
                row.model_name,
                row.prompt_version,
                row.created_at,
            )
            for row in rows
        ]


def test_classification_persists_history_and_urgency_priority(
    classification_client: tuple[TestClient, StubClassificationProvider],
    session_factory: sessionmaker[Session],
) -> None:
    client, provider = classification_client
    ticket_id = create_ticket(
        session_factory,
        status=TicketStatus.RESOLVED,
        priority=TicketPriority.LOW,
    )
    resolved_at = datetime(2026, 1, 1, tzinfo=timezone.utc)
    with session_factory() as session:
        ticket = session.get(Ticket, ticket_id)
        assert ticket is not None
        ticket.resolved_at = resolved_at
        session.commit()

    provider.results = [classification_result(TicketUrgency.CRITICAL)]
    response = client.post(f"/api/v1/tickets/{ticket_id}/classify")

    assert response.status_code == 200
    body = response.json()
    assert body["ticket_id"] == ticket_id
    assert body["urgency"] == "critical"
    assert body["priority"] == "urgent"
    assert body["intent"] == "complaint"
    assert body["extracted_entities"] == [
        {"name": "product", "value": "Widget"},
        {"name": "order_id", "value": "ORD-42"},
    ]
    assert body["model_name"]
    assert body["prompt_version"] == "v1"
    assert provider.calls == [
        "Subject: Damaged product\n\nDescription: The widget arrived damaged."
    ]

    ticket, history = load_ticket_state(session_factory, ticket_id)
    assert ticket.priority == TicketPriority.URGENT
    assert ticket.status == TicketStatus.RESOLVED
    assert ticket.resolved_at.replace(tzinfo=timezone.utc) == resolved_at
    assert len(history) == 1
    assert history[0].priority == TicketPriority.URGENT
    assert history[0].extracted_entities == [
        {"name": "product", "value": "Widget"},
        {"name": "order_id", "value": "ORD-42"},
    ]


def test_each_successful_classification_appends_history(
    classification_client: tuple[TestClient, StubClassificationProvider],
    session_factory: sessionmaker[Session],
) -> None:
    client, provider = classification_client
    ticket_id = create_ticket(session_factory)
    provider.results = [
        classification_result(TicketUrgency.HIGH),
        classification_result(TicketUrgency.LOW),
    ]

    first = client.post(f"/api/v1/tickets/{ticket_id}/classify")
    second = client.post(f"/api/v1/tickets/{ticket_id}/classify")

    assert first.status_code == second.status_code == 200
    assert first.json()["id"] != second.json()["id"]
    assert [entry.priority for entry in load_ticket_state(session_factory, ticket_id)[1]] == [
        TicketPriority.HIGH,
        TicketPriority.LOW,
    ]
    assert provider.calls == [
        "Subject: Damaged product\n\nDescription: The widget arrived damaged.",
        "Subject: Damaged product\n\nDescription: The widget arrived damaged.",
    ]


def test_missing_ticket_does_not_call_provider(
    classification_client: tuple[TestClient, StubClassificationProvider],
) -> None:
    client, provider = classification_client

    response = client.post("/api/v1/tickets/999/classify")

    assert response.status_code == 404
    assert provider.calls == []


def test_provider_initialization_failure_is_sanitized(
    client: TestClient,
    session_factory: sessionmaker[Session],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ticket_id = create_ticket(session_factory)

    def fail_provider_initialization() -> None:
        raise ClassificationProviderError("private initialization detail")

    monkeypatch.setattr(
        classification_dependency,
        "GeminiClassificationProvider",
        fail_provider_initialization,
    )

    response = client.post(f"/api/v1/tickets/{ticket_id}/classify")

    assert response.status_code == 502
    assert "private initialization detail" not in response.text


@pytest.mark.parametrize(
    ("error", "expected_status"),
    [
        (ClassificationTimeoutError("private timeout detail"), 504),
        (ClassificationProviderError("private provider detail"), 502),
        (ClassificationBlockedError("private blocked detail"), 502),
        (ClassificationResponseError("private malformed detail"), 502),
    ],
)
def test_provider_failures_do_not_modify_ticket(
    client: TestClient,
    session_factory: sessionmaker[Session],
    monkeypatch: pytest.MonkeyPatch,
    error: Exception,
    expected_status: int,
) -> None:
    provider = StubClassificationProvider(error=error)
    monkeypatch.setitem(
        app.dependency_overrides,
        get_classification_provider,
        lambda: provider,
    )
    ticket_id = create_ticket(session_factory, priority=TicketPriority.LOW)

    response = client.post(f"/api/v1/tickets/{ticket_id}/classify")

    assert response.status_code == expected_status
    assert "private" not in response.text
    ticket, history = load_ticket_state(session_factory, ticket_id)
    assert ticket.priority == TicketPriority.LOW
    assert history == []


def test_persistence_failure_rolls_back_history_and_priority(
    client: TestClient,
    session_factory: sessionmaker[Session],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    provider = StubClassificationProvider()
    monkeypatch.setitem(
        app.dependency_overrides,
        get_classification_provider,
        lambda: provider,
    )
    ticket_id = create_ticket(session_factory, priority=TicketPriority.LOW)

    def fail_commit_dependency() -> Any:
        with session_factory() as session:
            def fail_commit() -> None:
                raise SQLAlchemyError("private database detail")

            session.commit = fail_commit  # type: ignore[method-assign]
            yield session

    monkeypatch.setitem(app.dependency_overrides, get_db, fail_commit_dependency)

    response = client.post(f"/api/v1/tickets/{ticket_id}/classify")

    assert response.status_code == 500
    assert "private database detail" not in response.text
    ticket, history = load_ticket_state(session_factory, ticket_id)
    assert ticket.priority == TicketPriority.LOW
    assert history == []


def test_changed_ticket_content_is_not_classified_or_persisted(
    client: TestClient,
    session_factory: sessionmaker[Session],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ticket_id = create_ticket(session_factory, priority=TicketPriority.LOW)

    def change_content() -> None:
        with session_factory() as session:
            ticket = session.get(Ticket, ticket_id)
            assert ticket is not None
            ticket.description = "The customer updated the issue."
            session.commit()

    provider = StubClassificationProvider(on_classify=change_content)
    monkeypatch.setitem(
        app.dependency_overrides,
        get_classification_provider,
        lambda: provider,
    )

    response = client.post(f"/api/v1/tickets/{ticket_id}/classify")

    assert response.status_code == 409
    ticket, history = load_ticket_state(session_factory, ticket_id)
    assert ticket.description == "The customer updated the issue."
    assert ticket.priority == TicketPriority.LOW
    assert history == []


def test_classification_provider_dependency_closes_its_client(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class CloseTrackingProvider:
        closed = False

        async def aclose(self) -> None:
            self.closed = True

    provider = CloseTrackingProvider()
    monkeypatch.setattr(
        classification_dependency,
        "GeminiClassificationProvider",
        lambda: provider,
    )

    async def consume_dependency() -> object:
        dependency = classification_dependency.get_classification_provider()
        yielded_provider = await anext(dependency)
        await dependency.aclose()
        return yielded_provider

    yielded_provider = asyncio.run(consume_dependency())

    assert yielded_provider is provider
    assert provider.closed


def test_get_classification_history_is_newest_first_and_paginated(
    client: TestClient,
    session_factory: sessionmaker[Session],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ticket_id = create_ticket(session_factory)
    older = datetime(2026, 1, 1, tzinfo=timezone.utc)
    newest = datetime(2026, 1, 2, tzinfo=timezone.utc)
    first_id = create_classification(session_factory, ticket_id, older)
    second_id = create_classification(session_factory, ticket_id, newest)
    third_id = create_classification(session_factory, ticket_id, newest)
    records_before = classification_rows(session_factory, ticket_id)

    def fail_if_provider_is_created() -> None:
        raise AssertionError("Classification history must not invoke Gemini.")

    monkeypatch.setattr(
        classification_dependency,
        "GeminiClassificationProvider",
        fail_if_provider_is_created,
    )

    default_response = client.get(
        f"/api/v1/tickets/{ticket_id}/classifications"
    )
    first_page = client.get(
        f"/api/v1/tickets/{ticket_id}/classifications?limit=2&offset=0"
    )
    second_page = client.get(
        f"/api/v1/tickets/{ticket_id}/classifications?limit=2&offset=2"
    )
    records_after = classification_rows(session_factory, ticket_id)

    assert default_response.status_code == 200
    assert default_response.json()["limit"] == 20
    assert [item["id"] for item in default_response.json()["items"]] == [
        third_id,
        second_id,
        first_id,
    ]
    assert first_page.status_code == 200
    assert first_page.json()["total"] == 3
    assert first_page.json()["limit"] == 2
    assert first_page.json()["offset"] == 0
    assert [item["id"] for item in first_page.json()["items"]] == [third_id, second_id]
    classification_fields = {
        "id",
        "ticket_id",
        "intent",
        "category",
        "sentiment",
        "urgency",
        "priority",
        "confidence",
        "extracted_entities",
        "reasoning_summary",
        "suggested_action",
        "model_name",
        "prompt_version",
        "created_at",
    }
    assert set(first_page.json()["items"][0]) == classification_fields
    assert (
        TicketClassificationResponse.model_validate(
            first_page.json()["items"][0]
        ).ticket_id
        == ticket_id
    )
    assert second_page.status_code == 200
    assert second_page.json()["total"] == 3
    assert [item["id"] for item in second_page.json()["items"]] == [first_id]
    assert records_after == records_before


def test_get_classification_history_returns_empty_items(
    client: TestClient,
    session_factory: sessionmaker[Session],
) -> None:
    ticket_id = create_ticket(session_factory)

    response = client.get(f"/api/v1/tickets/{ticket_id}/classifications")

    assert response.status_code == 200
    assert response.json() == {
        "items": [],
        "total": 0,
        "limit": 20,
        "offset": 0,
    }


def test_get_classification_history_returns_404_for_missing_ticket(
    client: TestClient,
) -> None:
    response = client.get("/api/v1/tickets/999/classifications")

    assert response.status_code == 404


@pytest.mark.parametrize(
    "query",
    ["limit=0", "limit=101", "offset=-1"],
)
def test_get_classification_history_validates_pagination(
    client: TestClient,
    session_factory: sessionmaker[Session],
    query: str,
) -> None:
    ticket_id = create_ticket(session_factory)

    response = client.get(
        f"/api/v1/tickets/{ticket_id}/classifications?{query}"
    )

    assert response.status_code == 422
