from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from app.models import Customer


def test_customer_resolution_normalizes_email_and_returns_no_private_details(
    unauthenticated_client: TestClient,
    session_factory: sessionmaker[Session],
    integration_headers: dict[str, str],
) -> None:
    with session_factory() as session:
        existing = Customer(
            full_name="Existing Customer",
            email="Existing.Customer@Example.com",
        )
        session.add(existing)
        session.commit()
        existing_id = existing.id

    response = unauthenticated_client.post(
        "/api/v1/customers/resolve",
        json={
            "full_name": "Website Customer",
            "email": "existing.customer@example.com",
            "phone": "+1-555-0100",
        },
        headers=integration_headers,
    )

    assert response.status_code == 200
    assert response.json() == {"customer_id": existing_id}
    assert "Existing.Customer@Example.com" not in response.text
    assert "Website Customer" not in response.text
    with session_factory() as session:
        assert session.query(Customer).count() == 1


def test_customer_resolution_creates_and_reuses_normalized_customer(
    unauthenticated_client: TestClient,
    session_factory: sessionmaker[Session],
    integration_headers: dict[str, str],
) -> None:
    first = unauthenticated_client.post(
        "/api/v1/customers/resolve",
        json={
            "full_name": "New Customer",
            "email": "New.Customer@Example.com",
        },
        headers=integration_headers,
    )
    second = unauthenticated_client.post(
        "/api/v1/customers/resolve",
        json={
            "full_name": "Changed Display Name",
            "email": "new.customer@example.com",
        },
        headers=integration_headers,
    )

    assert first.status_code == second.status_code == 200
    assert first.json() == second.json()
    assert set(first.json()) == {"customer_id"}
    with session_factory() as session:
        customers = session.query(Customer).all()
        assert len(customers) == 1
        assert customers[0].email == "new.customer@example.com"


def test_customer_resolution_requires_integration_authentication(
    unauthenticated_client: TestClient,
    integration_headers: dict[str, str],
) -> None:
    response = unauthenticated_client.post(
        "/api/v1/customers/resolve",
        json={
            "full_name": "New Customer",
            "email": "new.customer@example.com",
        },
        headers={"Authorization": "Bearer not-a-staff-session"},
    )

    assert response.status_code == 401
    assert "new.customer@example.com" not in response.text
