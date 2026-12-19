from datetime import datetime, timedelta, timezone

import jwt
import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import settings
from app.dependencies.auth import (
    require_admin,
    require_roles,
    require_support_agent,
)
from app.models import User, UserRole
from app.security.passwords import hash_password, verify_password
from app.security.tokens import (
    AccessTokenConfigurationError,
    create_access_token,
)

TEST_JWT_SECRET = "test-only-signing-key-with-at-least-32-bytes"


@pytest.fixture(autouse=True)
def configure_test_jwt(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        settings,
        "jwt_secret_key",
        SecretStr(TEST_JWT_SECRET),
    )
    monkeypatch.setattr(settings, "jwt_access_token_expire_minutes", 10)


def create_user(
    session_factory: sessionmaker[Session],
    *,
    email: str = "agent@example.com",
    password: str = "test-password",
    role: UserRole = UserRole.SUPPORT_AGENT,
    is_active: bool = True,
) -> int:
    with session_factory() as session:
        user = User(
            full_name="Test Staff User",
            email=email,
            password_hash=hash_password(password),
            role=role,
            is_active=is_active,
        )
        session.add(user)
        session.commit()
        session.refresh(user)
        return user.id


def test_password_hashing_uses_argon2id_and_verifies_password() -> None:
    encoded = hash_password("correct horse battery staple")

    assert encoded.startswith("$argon2id$")
    assert verify_password("correct horse battery staple", encoded)
    assert not verify_password("incorrect", encoded)


def test_successful_login_returns_bearer_token_without_password_hash(
    unauthenticated_client: TestClient,
    session_factory: sessionmaker[Session],
) -> None:
    password_hash = hash_password("correct-password")
    with session_factory() as session:
        session.add(
            User(
                full_name="A Support Agent",
                email="agent@example.com",
                password_hash=password_hash,
                role=UserRole.SUPPORT_AGENT,
                is_active=True,
            )
        )
        session.commit()

    response = unauthenticated_client.post(
        "/api/v1/auth/login",
        json={
            "email": "AGENT@example.com",
            "password": "correct-password",
        },
    )

    assert response.status_code == 200
    body = response.json()
    assert body["token_type"] == "bearer"
    assert body["expires_in"] == 600
    assert password_hash not in response.text
    assert body["access_token"]


def test_login_fails_closed_when_jwt_secret_is_missing(
    unauthenticated_client: TestClient,
    session_factory: sessionmaker[Session],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    create_user(session_factory)
    monkeypatch.setattr(settings, "jwt_secret_key", None)

    response = unauthenticated_client.post(
        "/api/v1/auth/login",
        json={
            "email": "agent@example.com",
            "password": "test-password",
        },
    )

    assert response.status_code == 503
    assert response.json() == {
        "detail": "Authentication service is unavailable."
    }


def test_jwt_secret_must_be_at_least_32_bytes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "jwt_secret_key", SecretStr("too-short"))

    with pytest.raises(AccessTokenConfigurationError):
        create_access_token(1)


@pytest.mark.parametrize(
    "credentials",
    [
        {"email": "agent@example.com", "password": "incorrect-password"},
        {"email": "unknown@example.com", "password": "incorrect-password"},
    ],
)
def test_login_rejects_bad_credentials_with_generic_error(
    unauthenticated_client: TestClient,
    session_factory: sessionmaker[Session],
    credentials: dict[str, str],
) -> None:
    create_user(session_factory)

    response = unauthenticated_client.post(
        "/api/v1/auth/login",
        json=credentials,
    )

    assert response.status_code == 401
    assert response.json() == {"detail": "Invalid email or password."}
    assert response.headers["www-authenticate"] == "Bearer"


def test_login_rejects_inactive_user(
    unauthenticated_client: TestClient,
    session_factory: sessionmaker[Session],
) -> None:
    create_user(session_factory, is_active=False)

    response = unauthenticated_client.post(
        "/api/v1/auth/login",
        json={
            "email": "agent@example.com",
            "password": "test-password",
        },
    )

    assert response.status_code == 401
    assert response.json() == {"detail": "Invalid email or password."}


def test_invalid_login_payload_does_not_echo_password(
    unauthenticated_client: TestClient,
) -> None:
    secret_value = "PRIVATE_LOGIN_PASSWORD_" * 60

    response = unauthenticated_client.post(
        "/api/v1/auth/login",
        json={
            "email": "agent@example.com",
            "password": secret_value,
        },
    )

    assert response.status_code == 422
    assert secret_value not in response.text


@pytest.mark.parametrize(
    "authorization",
    [
        None,
        "Bearer invalid.token.value",
    ],
)
def test_me_rejects_missing_or_invalid_token(
    unauthenticated_client: TestClient,
    authorization: str | None,
) -> None:
    headers = {"Authorization": authorization} if authorization else {}

    response = unauthenticated_client.get(
        "/api/v1/auth/me",
        headers=headers,
    )

    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"


def test_me_rejects_expired_token(
    unauthenticated_client: TestClient,
    session_factory: sessionmaker[Session],
) -> None:
    user_id = create_user(session_factory)
    expired_token = jwt.encode(
        {
            "sub": str(user_id),
            "exp": datetime.now(timezone.utc) - timedelta(seconds=1),
        },
        TEST_JWT_SECRET,
        algorithm="HS256",
    )

    response = unauthenticated_client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {expired_token}"},
    )

    assert response.status_code == 401


def test_me_rejects_token_signed_with_wrong_key(
    unauthenticated_client: TestClient,
    session_factory: sessionmaker[Session],
) -> None:
    user_id = create_user(session_factory)
    invalid_token = jwt.encode(
        {
            "sub": str(user_id),
            "exp": datetime.now(timezone.utc) + timedelta(minutes=5),
        },
        "different-test-signing-key-that-is-at-least-32-bytes",
        algorithm="HS256",
    )

    response = unauthenticated_client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {invalid_token}"},
    )

    assert response.status_code == 401


def test_me_returns_current_user_without_password_hash(
    unauthenticated_client: TestClient,
    session_factory: sessionmaker[Session],
) -> None:
    user_id = create_user(session_factory)
    with session_factory() as session:
        password_hash = session.get(User, user_id).password_hash
    token = create_access_token(user_id)

    response = unauthenticated_client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["id"] == user_id
    assert body["email"] == "agent@example.com"
    assert body["role"] == "support_agent"
    assert "password_hash" not in body
    assert password_hash not in response.text


def test_inactive_user_token_is_revoked_on_next_request(
    unauthenticated_client: TestClient,
    session_factory: sessionmaker[Session],
) -> None:
    user_id = create_user(session_factory)
    token = create_access_token(user_id)
    with session_factory() as session:
        user = session.get(User, user_id)
        user.is_active = False
        session.commit()

    response = unauthenticated_client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 401


def test_route_roles_allow_staff_and_reserve_document_management_for_admins(
    unauthenticated_client: TestClient,
    session_factory: sessionmaker[Session],
) -> None:
    admin_id = create_user(
        session_factory,
        email="admin@example.com",
        role=UserRole.ADMIN,
    )
    agent_id = create_user(session_factory)
    admin_token = create_access_token(admin_id)
    agent_token = create_access_token(agent_id)

    agent_tickets = unauthenticated_client.get(
        "/api/v1/tickets",
        headers={"Authorization": f"Bearer {agent_token}"},
    )
    agent_documents = unauthenticated_client.get(
        "/api/v1/knowledge/documents",
        headers={"Authorization": f"Bearer {agent_token}"},
    )
    admin_documents = unauthenticated_client.get(
        "/api/v1/knowledge/documents",
        headers={"Authorization": f"Bearer {admin_token}"},
    )

    assert agent_tickets.status_code == 200
    assert agent_documents.status_code == 403
    assert admin_documents.status_code == 200


@pytest.mark.parametrize(
    ("path", "payload"),
    [
        (
            "/api/v1/knowledge/search",
            {"query": "Where is the refund policy?"},
        ),
        (
            "/api/v1/knowledge/answer",
            {"query": "Where is the refund policy?"},
        ),
        (
            "/api/v1/tickets/1/draft-response",
            None,
        ),
    ],
)
def test_knowledge_and_draft_routes_require_a_bearer_token(
    unauthenticated_client: TestClient,
    path: str,
    payload: dict[str, str] | None,
) -> None:
    response = unauthenticated_client.post(path, json=payload)

    assert response.status_code == 401


def test_reusable_role_dependencies_enforce_exact_roles() -> None:
    agent = User(role=UserRole.SUPPORT_AGENT)
    admin = User(role=UserRole.ADMIN)
    either_staff_role = require_roles(
        UserRole.ADMIN,
        UserRole.SUPPORT_AGENT,
    )

    assert require_support_agent(agent) is agent
    assert require_admin(admin) is admin
    assert either_staff_role(agent) is agent
    assert either_staff_role(admin) is admin
    with pytest.raises(HTTPException) as error:
        require_admin(agent)
    assert error.value.status_code == 403
    with pytest.raises(HTTPException) as error:
        require_support_agent(admin)
    assert error.value.status_code == 403
    with pytest.raises(ValueError):
        require_roles()


def test_openapi_marks_staff_routes_as_bearer_protected(
    unauthenticated_client: TestClient,
) -> None:
    schema = unauthenticated_client.get("/openapi.json").json()
    paths = schema["paths"]

    assert "security" not in paths["/api/v1/auth/login"]["post"]
    assert paths["/api/v1/auth/me"]["get"]["security"]
    assert paths["/api/v1/tickets"]["get"]["security"]
    assert paths["/api/v1/knowledge/documents"]["get"]["security"]
