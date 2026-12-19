from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.dependencies.auth import get_current_user
from app.dependencies.database import get_db
from app.dependencies.integration_auth import require_staff_or_n8n_integration
from app.core.config import settings
from app.main import app
from app.models import Base, User, UserRole

TEST_N8N_INTEGRATION_SECRET = "test-only-intake-key-with-32-bytes-minimum"


@pytest.fixture
def session_factory() -> Iterator[sessionmaker[Session]]:
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    @event.listens_for(engine, "connect")
    def enable_foreign_keys(connection, _record) -> None:
        cursor = connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(engine)
    test_session_factory: sessionmaker[Session] = sessionmaker(
        bind=engine,
        autoflush=False,
    )
    try:
        yield test_session_factory
    finally:
        Base.metadata.drop_all(engine)
        engine.dispose()


@pytest.fixture
def client(session_factory: sessionmaker[Session]) -> Iterator[TestClient]:
    def override_get_db() -> Iterator[Session]:
        with session_factory() as session:
            yield session

    def override_current_user() -> User:
        return User(
            id=1,
            full_name="Test Administrator",
            email="test-admin@example.com",
            role=UserRole.ADMIN,
            is_active=True,
        )

    previous_get_db = app.dependency_overrides.get(get_db)
    previous_current_user = app.dependency_overrides.get(get_current_user)
    previous_staff_or_integration = app.dependency_overrides.get(
        require_staff_or_n8n_integration
    )
    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_current_user] = override_current_user
    app.dependency_overrides[
        require_staff_or_n8n_integration
    ] = override_current_user
    try:
        with TestClient(app) as test_client:
            yield test_client
    finally:
        if previous_get_db is None:
            app.dependency_overrides.pop(get_db, None)
        else:
            app.dependency_overrides[get_db] = previous_get_db
        if previous_current_user is None:
            app.dependency_overrides.pop(get_current_user, None)
        else:
            app.dependency_overrides[get_current_user] = previous_current_user
        if previous_staff_or_integration is None:
            app.dependency_overrides.pop(
                require_staff_or_n8n_integration,
                None,
            )
        else:
            app.dependency_overrides[
                require_staff_or_n8n_integration
            ] = previous_staff_or_integration


@pytest.fixture
def unauthenticated_client(client: TestClient) -> Iterator[TestClient]:
    previous_current_user = app.dependency_overrides.pop(
        get_current_user,
        None,
    )
    previous_staff_or_integration = app.dependency_overrides.pop(
        require_staff_or_n8n_integration,
        None,
    )
    try:
        yield client
    finally:
        if previous_current_user is not None:
            app.dependency_overrides[get_current_user] = previous_current_user
        if previous_staff_or_integration is not None:
            app.dependency_overrides[
                require_staff_or_n8n_integration
            ] = previous_staff_or_integration


@pytest.fixture
def integration_headers(
    monkeypatch: pytest.MonkeyPatch,
) -> dict[str, str]:
    monkeypatch.setattr(
        settings,
        "n8n_integration_secret",
        SecretStr(TEST_N8N_INTEGRATION_SECRET),
    )
    return {"X-N8N-Integration-Key": TEST_N8N_INTEGRATION_SECRET}
