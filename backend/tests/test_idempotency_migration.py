import importlib.util
from pathlib import Path
from types import ModuleType

import pytest
import sqlalchemy as sa
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy.exc import IntegrityError


MIGRATION_PATH = (
    Path(__file__).resolve().parents[1]
    / "alembic"
    / "versions"
    / "c16f6ea7caaa_add_integration_idempotency.py"
)


def load_migration() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "add_integration_idempotency",
        MIGRATION_PATH,
    )
    assert spec is not None
    assert spec.loader is not None
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    return migration


def create_customers_table(connection: sa.Connection) -> None:
    metadata = sa.MetaData()
    sa.Table(
        "customers",
        metadata,
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("email", sa.String(320), nullable=False, unique=True),
    )
    metadata.create_all(connection)


def test_migration_adds_and_drops_idempotency_and_normalized_email_index() -> None:
    migration = load_migration()
    engine = sa.create_engine("sqlite+pysqlite:///:memory:")
    with engine.begin() as connection:
        create_customers_table(connection)
        connection.execute(
            sa.text("INSERT INTO customers (email) VALUES (:email)"),
            {"email": "Existing@Example.com"},
        )
        with Operations.context(MigrationContext.configure(connection)):
            migration.upgrade()

        assert "idempotency_records" in sa.inspect(connection).get_table_names()
        index_names = set(
            connection.execute(
                sa.text(
                    "SELECT name FROM sqlite_master WHERE type = 'index'"
                )
            ).scalars()
        )
        assert "uq_customers_email_normalized" in index_names
        with connection.begin_nested():
            with pytest.raises(IntegrityError):
                connection.execute(
                    sa.text("INSERT INTO customers (email) VALUES (:email)"),
                    {"email": "existing@example.com"},
                )

        with Operations.context(MigrationContext.configure(connection)):
            migration.downgrade()
        assert "idempotency_records" not in sa.inspect(connection).get_table_names()
    engine.dispose()


def test_migration_rejects_case_insensitive_customer_duplicates() -> None:
    migration = load_migration()
    engine = sa.create_engine("sqlite+pysqlite:///:memory:")
    with engine.begin() as connection:
        create_customers_table(connection)
        connection.execute(
            sa.text(
                "INSERT INTO customers (email) VALUES "
                "('duplicate@example.com'), ('DUPLICATE@example.com')"
            )
        )

        with Operations.context(MigrationContext.configure(connection)):
            with pytest.raises(
                RuntimeError,
                match="case-insensitive duplicate customer emails",
            ):
                migration.upgrade()
        assert "idempotency_records" not in sa.inspect(connection).get_table_names()
    engine.dispose()
