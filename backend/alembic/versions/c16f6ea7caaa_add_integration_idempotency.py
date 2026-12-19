"""add integration idempotency and normalized customer email uniqueness

Revision ID: c16f6ea7caaa
Revises: a641d9c720eb
Create Date: 2026-12-19 19:26:10.951000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "c16f6ea7caaa"
down_revision: Union[str, None] = "a641d9c720eb"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    duplicate = op.get_bind().execute(
        sa.text(
            "SELECT 1 FROM customers "
            "GROUP BY lower(email) HAVING count(*) > 1 LIMIT 1"
        )
    ).first()
    if duplicate is not None:
        raise RuntimeError(
            "Cannot enforce normalized customer email uniqueness until "
            "case-insensitive duplicate customer emails are reconciled."
        )

    op.create_index(
        "uq_customers_email_normalized",
        "customers",
        [sa.text("lower(email)")],
        unique=True,
    )
    op.create_table(
        "idempotency_records",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("operation", sa.String(length=64), nullable=False),
        sa.Column("resource_scope", sa.String(length=128), nullable=False),
        sa.Column("key_hash", sa.String(length=64), nullable=False),
        sa.Column("request_hash", sa.String(length=64), nullable=False),
        sa.Column("result_type", sa.String(length=32), nullable=True),
        sa.Column("result_id", sa.Integer(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "length(key_hash) = 64",
            name="ck_idempotency_records_key_hash_length",
        ),
        sa.CheckConstraint(
            "length(request_hash) = 64",
            name="ck_idempotency_records_request_hash_length",
        ),
        sa.CheckConstraint(
            "(result_type IS NULL AND result_id IS NULL) OR "
            "(result_type IS NOT NULL AND result_id IS NOT NULL)",
            name="ck_idempotency_records_result_reference",
        ),
        sa.CheckConstraint(
            "result_type IS NULL OR "
            "result_type IN ('ticket', 'classification', 'draft')",
            name="ck_idempotency_records_result_type",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_idempotency_records"),
        sa.UniqueConstraint(
            "operation",
            "resource_scope",
            "key_hash",
            name="uq_idempotency_records_scope_key",
        ),
    )
    op.create_index(
        "ix_idempotency_records_created_at",
        "idempotency_records",
        ["created_at"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(
        "ix_idempotency_records_created_at",
        table_name="idempotency_records",
    )
    op.drop_table("idempotency_records")
    op.drop_index(
        "uq_customers_email_normalized",
        table_name="customers",
    )
