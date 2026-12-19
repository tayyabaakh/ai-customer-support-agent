import hmac
import logging
from collections.abc import Sequence

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from qdrant_client import models
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import settings
from app.dependencies.answer_generation import get_answer_generation_service
from app.dependencies.classification import get_classification_provider
from app.dependencies.embeddings import get_embedding_service
from app.dependencies.qdrant import get_qdrant_store
from app.dependencies import integration_auth
from app.main import app
from app.models import Customer, Ticket, TicketSource, User, UserRole
from app.schemas.classification import (
    ClassificationResult,
    TicketCategory,
    TicketIntent,
    TicketSentiment,
    TicketUrgency,
)
from app.security.tokens import create_access_token
from app.services.knowledge_base.answer_generation import GeneratedAnswer

TEST_INTEGRATION_SECRET = "test-only-n8n-secret-with-at-least-32-bytes"


@pytest.fixture(autouse=True)
def configure_integration_auth(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        settings,
        "n8n_integration_secret",
        SecretStr(TEST_INTEGRATION_SECRET),
    )
    monkeypatch.setattr(
        settings,
        "jwt_secret_key",
        SecretStr("test-only-staff-jwt-secret-with-32-bytes-minimum"),
    )


def create_ticket(
    session_factory: sessionmaker[Session],
    *,
    source: TicketSource,
    ticket_number: str = "T-N8N-1",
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
            subject="Website support request",
            description="Please help with a recent purchase.",
            source=source,
        )
        session.add(ticket)
        session.commit()
        return ticket.id


def create_staff_user(
    session_factory: sessionmaker[Session],
) -> int:
    with session_factory() as session:
        user = User(
            full_name="Test Support Agent",
            email="n8n-compat@example.com",
            password_hash=None,
            role=UserRole.SUPPORT_AGENT,
            is_active=True,
        )
        session.add(user)
        session.commit()
        session.refresh(user)
        return user.id


def new_customer(
    session_factory: sessionmaker[Session],
) -> int:
    with session_factory() as session:
        customer = Customer(
            full_name="New Website Customer",
            email="new-website-customer@example.com",
        )
        session.add(customer)
        session.commit()
        session.refresh(customer)
        return customer.id


def ticket_payload(
    customer_id: int,
    *,
    ticket_number: str = "T-N8N-CREATE-1",
    source: str = "website",
) -> dict[str, object]:
    return {
        "ticket_number": ticket_number,
        "customer_id": customer_id,
        "subject": "Website order question",
        "description": "The customer needs help with an order.",
        "source": source,
    }


class StubClassificationProvider:
    async def classify(self, _customer_message: str) -> ClassificationResult:
        return ClassificationResult(
            intent=TicketIntent.GENERAL_INQUIRY,
            category=TicketCategory.GENERAL,
            sentiment=TicketSentiment.NEUTRAL,
            urgency=TicketUrgency.LOW,
            confidence=0.9,
            extracted_entities=[],
            reasoning_summary="The customer asks for order assistance.",
            suggested_action="Review the request.",
        )


class StubEmbeddingService:
    async def embed_query(self, _query: str) -> list[float]:
        return [0.0] * 768


class StubQdrantStore:
    async def search_similar(
        self,
        _query_vector: Sequence[float],
        *,
        limit: int,
        query_filter: models.Filter | None = None,
    ) -> list[models.ScoredPoint]:
        return []


class StubAnswerGenerationService:
    async def generate_answer(self, _query, _passages) -> GeneratedAnswer:
        raise AssertionError("No passages should call answer generation.")


@pytest.fixture
def override_draft_dependencies(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setitem(
        app.dependency_overrides,
        get_embedding_service,
        lambda: StubEmbeddingService(),
    )
    monkeypatch.setitem(
        app.dependency_overrides,
        get_qdrant_store,
        lambda: StubQdrantStore(),
    )
    monkeypatch.setitem(
        app.dependency_overrides,
        get_answer_generation_service,
        lambda: StubAnswerGenerationService(),
    )


def test_valid_integration_key_creates_website_ticket(
    unauthenticated_client: TestClient,
    session_factory: sessionmaker[Session],
) -> None:
    customer_id = new_customer(session_factory)

    response = unauthenticated_client.post(
        "/api/v1/tickets",
        json=ticket_payload(customer_id),
        headers={
            integration_auth.N8N_INTEGRATION_HEADER: TEST_INTEGRATION_SECRET,
            "Idempotency-Key": "n8n-ticket-create-test-1",
        },
    )

    assert response.status_code == 201
    assert response.json()["source"] == "website"
    assert TEST_INTEGRATION_SECRET not in response.text


def test_invalid_or_missing_integration_key_is_rejected_without_leaks(
    unauthenticated_client: TestClient,
    session_factory: sessionmaker[Session],
    caplog: pytest.LogCaptureFixture,
) -> None:
    customer_id = new_customer(session_factory)
    caplog.set_level(logging.DEBUG)

    invalid_response = unauthenticated_client.post(
        "/api/v1/tickets",
        json=ticket_payload(customer_id),
        headers={
            integration_auth.N8N_INTEGRATION_HEADER: "incorrect-integration-key"
        },
    )
    missing_response = unauthenticated_client.post(
        "/api/v1/tickets",
        json=ticket_payload(
            customer_id,
            ticket_number="T-N8N-CREATE-2",
        ),
    )

    assert invalid_response.status_code == 401
    assert missing_response.status_code == 401
    for response in (invalid_response, missing_response):
        assert "incorrect-integration-key" not in response.text
        assert TEST_INTEGRATION_SECRET not in response.text
    assert TEST_INTEGRATION_SECRET not in caplog.text


@pytest.mark.parametrize(
    "configured_secret",
    [
        None,
        SecretStr("too-short"),
        SecretStr(" padded-integration-secret-with-more-than-32-bytes "),
    ],
)
def test_missing_or_malformed_server_secret_fails_closed(
    unauthenticated_client: TestClient,
    session_factory: sessionmaker[Session],
    monkeypatch: pytest.MonkeyPatch,
    configured_secret: SecretStr | None,
) -> None:
    customer_id = new_customer(session_factory)
    monkeypatch.setattr(
        settings,
        "n8n_integration_secret",
        configured_secret,
    )

    response = unauthenticated_client.post(
        "/api/v1/tickets",
        json=ticket_payload(customer_id),
        headers={
            integration_auth.N8N_INTEGRATION_HEADER: TEST_INTEGRATION_SECRET,
            "Idempotency-Key": "n8n-ticket-create-forbidden",
        },
    )

    assert response.status_code == 503
    assert response.json() == {
        "detail": "Integration authentication is unavailable."
    }
    assert TEST_INTEGRATION_SECRET not in response.text


def test_secret_validation_uses_constant_time_comparison(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[tuple[bytes, bytes]] = []
    real_compare_digest = hmac.compare_digest

    def observe_compare_digest(left: bytes, right: bytes) -> bool:
        calls.append((left, right))
        return real_compare_digest(left, right)

    monkeypatch.setattr(
        integration_auth.hmac,
        "compare_digest",
        observe_compare_digest,
    )

    integration_auth.get_n8n_integration(TEST_INTEGRATION_SECRET)

    assert calls == [
        (
            TEST_INTEGRATION_SECRET.encode("utf-8"),
            TEST_INTEGRATION_SECRET.encode("utf-8"),
        )
    ]


def test_integration_can_create_only_website_origin_tickets(
    unauthenticated_client: TestClient,
    session_factory: sessionmaker[Session],
) -> None:
    customer_id = new_customer(session_factory)

    response = unauthenticated_client.post(
        "/api/v1/tickets",
        json=ticket_payload(
            customer_id,
            source="manual",
        ),
        headers={
            integration_auth.N8N_INTEGRATION_HEADER: TEST_INTEGRATION_SECRET
        },
    )

    assert response.status_code == 403
    assert TEST_INTEGRATION_SECRET not in response.text


def test_staff_jwt_still_creates_nonwebsite_tickets(
    unauthenticated_client: TestClient,
    session_factory: sessionmaker[Session],
) -> None:
    customer_id = new_customer(session_factory)
    user_id = create_staff_user(session_factory)
    token = create_access_token(user_id)

    response = unauthenticated_client.post(
        "/api/v1/tickets",
        json=ticket_payload(
            customer_id,
            source="manual",
        ),
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 201
    assert response.json()["source"] == "manual"


def test_staff_jwt_still_classifies_nonwebsite_tickets(
    unauthenticated_client: TestClient,
    session_factory: sessionmaker[Session],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ticket_id = create_ticket(
        session_factory,
        source=TicketSource.MANUAL,
    )
    user_id = create_staff_user(session_factory)
    token = create_access_token(user_id)
    monkeypatch.setitem(
        app.dependency_overrides,
        get_classification_provider,
        lambda: StubClassificationProvider(),
    )

    response = unauthenticated_client.post(
        f"/api/v1/tickets/{ticket_id}/classify",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 200
    assert response.json()["ticket_id"] == ticket_id


def test_integration_can_classify_website_tickets_only(
    unauthenticated_client: TestClient,
    session_factory: sessionmaker[Session],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ticket_id = create_ticket(
        session_factory,
        source=TicketSource.WEBSITE,
    )
    manual_ticket_id = create_ticket(
        session_factory,
        source=TicketSource.MANUAL,
        ticket_number="T-N8N-MANUAL-1",
    )
    monkeypatch.setitem(
        app.dependency_overrides,
        get_classification_provider,
        lambda: StubClassificationProvider(),
    )
    headers = {
        integration_auth.N8N_INTEGRATION_HEADER: TEST_INTEGRATION_SECRET,
        "Idempotency-Key": "n8n-classify-test-1",
    }

    allowed = unauthenticated_client.post(
        f"/api/v1/tickets/{ticket_id}/classify",
        headers=headers,
    )
    forbidden = unauthenticated_client.post(
        f"/api/v1/tickets/{manual_ticket_id}/classify",
        headers=headers,
    )

    assert allowed.status_code == 200
    assert allowed.json()["ticket_id"] == ticket_id
    assert forbidden.status_code == 403


def test_integration_can_generate_website_drafts_only(
    unauthenticated_client: TestClient,
    session_factory: sessionmaker[Session],
    override_draft_dependencies: None,
) -> None:
    website_ticket_id = create_ticket(
        session_factory,
        source=TicketSource.WEBSITE,
    )
    manual_ticket_id = create_ticket(
        session_factory,
        source=TicketSource.MANUAL,
        ticket_number="T-N8N-MANUAL-2",
    )
    headers = {
        integration_auth.N8N_INTEGRATION_HEADER: TEST_INTEGRATION_SECRET,
        "Idempotency-Key": "n8n-draft-test-1",
    }

    allowed = unauthenticated_client.post(
        f"/api/v1/tickets/{website_ticket_id}/draft-response",
        headers=headers,
    )
    forbidden = unauthenticated_client.post(
        f"/api/v1/tickets/{manual_ticket_id}/draft-response",
        headers=headers,
    )

    assert allowed.status_code == 201
    assert allowed.json()["status"] == "pending_approval"
    assert allowed.json()["answerable"] is False
    assert forbidden.status_code == 403


def test_staff_jwt_still_generates_nonwebsite_drafts(
    unauthenticated_client: TestClient,
    session_factory: sessionmaker[Session],
    override_draft_dependencies: None,
) -> None:
    ticket_id = create_ticket(
        session_factory,
        source=TicketSource.MANUAL,
        ticket_number="T-N8N-STAFF-DRAFT",
    )
    user_id = create_staff_user(session_factory)
    token = create_access_token(user_id)

    response = unauthenticated_client.post(
        f"/api/v1/tickets/{ticket_id}/draft-response",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 201
    assert response.json()["status"] == "pending_approval"


def test_integration_credentials_cannot_access_unapproved_operations(
    unauthenticated_client: TestClient,
    session_factory: sessionmaker[Session],
) -> None:
    ticket_id = create_ticket(
        session_factory,
        source=TicketSource.WEBSITE,
    )
    headers = {
        integration_auth.N8N_INTEGRATION_HEADER: TEST_INTEGRATION_SECRET
    }
    requests = [
        unauthenticated_client.get("/api/v1/tickets", headers=headers),
        unauthenticated_client.get(
            "/api/v1/knowledge/documents",
            headers=headers,
        ),
        unauthenticated_client.get(
            f"/api/v1/tickets/{ticket_id}/drafts",
            headers=headers,
        ),
        unauthenticated_client.post(
            f"/api/v1/tickets/{ticket_id}/drafts/1/approve",
            json={},
            headers=headers,
        ),
        unauthenticated_client.post(
            f"/api/v1/tickets/{ticket_id}/drafts/1/reject",
            json={},
            headers=headers,
        ),
    ]

    assert all(response.status_code == 401 for response in requests)
    assert all(TEST_INTEGRATION_SECRET not in response.text for response in requests)


def test_integration_secret_is_not_published_in_openapi(
    unauthenticated_client: TestClient,
) -> None:
    openapi_text = unauthenticated_client.get("/openapi.json").text

    assert TEST_INTEGRATION_SECRET not in openapi_text
    assert integration_auth.N8N_INTEGRATION_HEADER not in openapi_text

