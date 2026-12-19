"""add ticket response drafts

Revision ID: a641d9c720eb
Revises: f978ace00020
Create Date: 2026-12-19 02:55:55.343000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "a641d9c720eb"
down_revision: Union[str, None] = "f978ace00020"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "ticket_response_drafts",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("ticket_id", sa.Integer(), nullable=False),
        sa.Column("response_text", sa.Text(), nullable=False),
        sa.Column(
            "status",
            sa.String(length=16),
            server_default="pending_approval",
            nullable=False,
        ),
        sa.Column("answerable", sa.Boolean(), nullable=False),
        sa.Column(
            "source_metadata",
            sa.JSON(),
            server_default=sa.text("'[]'"),
            nullable=False,
        ),
        sa.Column(
            "generated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("rejected_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("rejection_reason", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "status IN ('pending_approval', 'approved', 'rejected')",
            name="ck_ticket_response_drafts_status",
        ),
        sa.CheckConstraint(
            "("
            "status = 'pending_approval' AND approved_at IS NULL "
            "AND rejected_at IS NULL"
            ") OR ("
            "status = 'approved' AND approved_at IS NOT NULL "
            "AND rejected_at IS NULL AND rejection_reason IS NULL"
            ") OR ("
            "status = 'rejected' AND approved_at IS NULL "
            "AND rejected_at IS NOT NULL"
            ")",
            name="ck_ticket_response_drafts_lifecycle",
        ),
        sa.CheckConstraint(
            "rejection_reason IS NULL OR length(rejection_reason) <= 1000",
            name="ck_ticket_response_drafts_rejection_reason_length",
        ),
        sa.ForeignKeyConstraint(
            ["ticket_id"],
            ["tickets.id"],
            name="fk_ticket_response_drafts_ticket_id_tickets",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_ticket_response_drafts"),
    )
    op.create_index(
        "ix_ticket_response_drafts_ticket_id_created_at",
        "ticket_response_drafts",
        ["ticket_id", "created_at"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(
        "ix_ticket_response_drafts_ticket_id_created_at",
        table_name="ticket_response_drafts",
    )
    op.drop_table("ticket_response_drafts")
