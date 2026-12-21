import re
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from app.api.v1 import tickets as ticket_routes
from app.models import Customer, Ticket, TicketPriority, TicketStatus, User


def create_customer(session_factory: sessionmaker[Session]) -> int:
    with session_factory() as session:
        customer = Customer(
            full_name="Taylor Customer",
            email="taylor@example.com",
        )
        session.add(customer)
        session.commit()
        return customer.id


def create_ticket_payload(
    customer_id: int,
    ticket_number: str | None = None,
) -> dict[str, object]:
    payload: dict[str, object] = {
        "customer_id": customer_id,
        "subject": "Unable to access account",
        "description": "The customer cannot sign in.",
        "priority": "high",
        "source": "website",
    }
    if ticket_number is not None:
        payload["ticket_number"] = ticket_number
    return payload


def test_create_and_retrieve_ticket(
    client: TestClient,
    session_factory: sessionmaker[Session],
) -> None:
    customer_id = create_customer(session_factory)
    response = client.post(
        "/api/v1/tickets",
        json=create_ticket_payload(customer_id),
    )

    assert response.status_code == 201
    ticket = response.json()
    assert re.fullmatch(r"TKT-[A-F0-9]{32}", ticket["ticket_number"])
    assert ticket["customer_id"] == customer_id
    assert ticket["status"] == "open"
    assert ticket["priority"] == "high"
    assert ticket["resolved_at"] is None
    assert "password_hash" not in ticket
    assert "customer" not in ticket

    explicitly_resolved_payload = create_ticket_payload(customer_id)
    explicitly_resolved_payload["status"] = "resolved"
    explicitly_resolved = client.post(
        "/api/v1/tickets",
        json=explicitly_resolved_payload,
    )
    assert explicitly_resolved.status_code == 201
    assert explicitly_resolved.json()["status"] == "resolved"
    assert explicitly_resolved.json()["resolved_at"] is None

    retrieve_response = client.get(f"/api/v1/tickets/{ticket['id']}")
    assert retrieve_response.status_code == 200
    assert retrieve_response.json() == ticket


def test_create_rejects_invalid_input_and_unknown_customer(
    client: TestClient,
    session_factory: sessionmaker[Session],
) -> None:
    customer_id = create_customer(session_factory)
    invalid_payload = create_ticket_payload(customer_id, "T-2002")
    invalid_payload["subject"] = "   "

    invalid_response = client.post("/api/v1/tickets", json=invalid_payload)
    missing_customer_response = client.post(
        "/api/v1/tickets",
        json=create_ticket_payload(999, "T-2003"),
    )

    assert invalid_response.status_code == 422
    assert missing_customer_response.status_code == 404


def test_legacy_ticket_number_is_ignored_and_numbers_are_generated(
    client: TestClient,
    session_factory: sessionmaker[Session],
) -> None:
    customer_id = create_customer(session_factory)
    payload = create_ticket_payload(customer_id, "T-2004")

    first = client.post("/api/v1/tickets", json=payload)
    second = client.post("/api/v1/tickets", json=payload)

    assert first.status_code == 201
    assert second.status_code == 201
    assert first.json()["ticket_number"] != "T-2004"
    assert second.json()["ticket_number"] != "T-2004"
    assert first.json()["ticket_number"] != second.json()["ticket_number"]


def test_patch_updates_permitted_fields_and_can_unassign(
    client: TestClient,
    session_factory: sessionmaker[Session],
) -> None:
    customer_id = create_customer(session_factory)
    payload = create_ticket_payload(customer_id, "T-2005")

    with session_factory() as session:
        user = User(full_name="Morgan Agent", email="morgan@example.com")
        session.add(user)
        session.commit()
        payload["assigned_user_id"] = user.id

    create_response = client.post("/api/v1/tickets", json=payload)
    assert create_response.status_code == 201
    ticket_id = create_response.json()["id"]
    response = client.patch(
        f"/api/v1/tickets/{ticket_id}",
        json={
            "status": "in_progress",
            "priority": "urgent",
            "assigned_user_id": None,
        },
    )

    assert response.status_code == 200
    assert response.json()["status"] == TicketStatus.IN_PROGRESS.value
    assert response.json()["priority"] == TicketPriority.URGENT.value
    assert response.json()["assigned_user_id"] is None


def test_patch_rejects_empty_or_null_non_nullable_changes(
    client: TestClient,
    session_factory: sessionmaker[Session],
) -> None:
    customer_id = create_customer(session_factory)
    create_response = client.post(
        "/api/v1/tickets",
        json=create_ticket_payload(customer_id, "T-2006"),
    )
    ticket_id = create_response.json()["id"]

    empty_patch = client.patch(f"/api/v1/tickets/{ticket_id}", json={})
    null_subject_patch = client.patch(
        f"/api/v1/tickets/{ticket_id}",
        json={"subject": None},
    )

    assert empty_patch.status_code == 422
    assert null_subject_patch.status_code == 422


def test_resolving_ticket_sets_resolved_at(
    client: TestClient,
    session_factory: sessionmaker[Session],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    customer_id = create_customer(session_factory)
    ticket_id = client.post(
        "/api/v1/tickets",
        json=create_ticket_payload(customer_id, "T-2007"),
    ).json()["id"]
    expected_timestamp = datetime(2026, 12, 17, 12, tzinfo=timezone.utc)
    supplied_timezones = []

    class FixedClock:
        @staticmethod
        def now(tz: timezone) -> datetime:
            supplied_timezones.append(tz)
            return expected_timestamp

    monkeypatch.setattr(ticket_routes, "datetime", FixedClock)

    response = client.patch(
        f"/api/v1/tickets/{ticket_id}",
        json={"status": "resolved"},
    )

    assert response.status_code == 200
    assert response.json()["status"] == "resolved"
    assert response.json()["resolved_at"] is not None
    resolved_at = datetime.fromisoformat(response.json()["resolved_at"])
    assert resolved_at.replace(tzinfo=timezone.utc) == expected_timestamp
    assert supplied_timezones == [timezone.utc]


@pytest.mark.parametrize("new_status", ["open", "in_progress"])
def test_reopening_resolved_ticket_clears_resolved_at(
    client: TestClient,
    session_factory: sessionmaker[Session],
    new_status: str,
) -> None:
    customer_id = create_customer(session_factory)
    ticket_id = client.post(
        "/api/v1/tickets",
        json=create_ticket_payload(customer_id, f"T-2008-{new_status}"),
    ).json()["id"]
    resolve_response = client.patch(
        f"/api/v1/tickets/{ticket_id}",
        json={"status": "resolved"},
    )
    assert resolve_response.json()["resolved_at"] is not None

    response = client.patch(
        f"/api/v1/tickets/{ticket_id}",
        json={"status": new_status},
    )

    assert response.status_code == 200
    assert response.json()["status"] == new_status
    assert response.json()["resolved_at"] is None


def test_unrelated_update_preserves_resolved_at(
    client: TestClient,
    session_factory: sessionmaker[Session],
) -> None:
    customer_id = create_customer(session_factory)
    ticket_id = client.post(
        "/api/v1/tickets",
        json=create_ticket_payload(customer_id, "T-2009"),
    ).json()["id"]
    resolve_response = client.patch(
        f"/api/v1/tickets/{ticket_id}",
        json={"status": "resolved"},
    )
    original_resolved_at = resolve_response.json()["resolved_at"]

    response = client.patch(
        f"/api/v1/tickets/{ticket_id}",
        json={"priority": "urgent", "subject": "Updated subject"},
    )

    assert response.status_code == 200
    assert response.json()["priority"] == "urgent"
    assert response.json()["subject"] == "Updated subject"
    assert response.json()["resolved_at"] == original_resolved_at


def test_invalid_status_returns_unprocessable_entity(
    client: TestClient,
    session_factory: sessionmaker[Session],
) -> None:
    customer_id = create_customer(session_factory)
    ticket_id = client.post(
        "/api/v1/tickets",
        json=create_ticket_payload(customer_id, "T-2010"),
    ).json()["id"]

    response = client.patch(
        f"/api/v1/tickets/{ticket_id}",
        json={"status": "not_a_ticket_status"},
    )

    assert response.status_code == 422


def test_missing_ticket_returns_not_found(client: TestClient) -> None:
    assert client.get("/api/v1/tickets/999").status_code == 404
    assert client.patch(
        "/api/v1/tickets/999",
        json={"status": "resolved"},
    ).status_code == 404


def test_list_tickets_returns_requested_page(
    client: TestClient,
    session_factory: sessionmaker[Session],
) -> None:
    customer_id = create_customer(session_factory)
    base_time = datetime(2026, 1, 1, tzinfo=timezone.utc)
    with session_factory() as session:
        for index in range(3):
            session.add(
                Ticket(
                    ticket_number=f"T-201{index}",
                    customer_id=customer_id,
                    subject=f"Ticket {index}",
                    description="Test ticket",
                    created_at=base_time + timedelta(days=index),
                )
            )
        session.commit()

    response = client.get("/api/v1/tickets?limit=2&offset=1")

    assert response.status_code == 200
    assert response.json()["total"] == 3
    assert response.json()["limit"] == 2
    assert response.json()["offset"] == 1
    assert [ticket["ticket_number"] for ticket in response.json()["items"]] == [
        "T-2011",
        "T-2010",
    ]


@pytest.mark.parametrize(
    "query",
    ["limit=0", "limit=101", "offset=-1"],
)
def test_list_tickets_validates_pagination(
    client: TestClient,
    query: str,
) -> None:
    response = client.get(f"/api/v1/tickets?{query}")

    assert response.status_code == 422
