from unittest.mock import Mock

import pytest
from sqlalchemy.orm import Session

from app import database
from app.dependencies import database as database_dependency


def test_session_factory_uses_existing_engine() -> None:
    session = database.SessionLocal()
    try:
        assert session.get_bind() is database.engine
    finally:
        session.close()


def test_get_db_closes_session_after_generator_error(monkeypatch) -> None:
    session = Mock(spec=Session)
    monkeypatch.setattr(database_dependency, "SessionLocal", lambda: session)
    dependency = database_dependency.get_db()

    assert next(dependency) is session
    with pytest.raises(RuntimeError, match="request failed"):
        dependency.throw(RuntimeError("request failed"))

    session.close.assert_called_once_with()
