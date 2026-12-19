"""add knowledge document registry

Revision ID: f978ace00020
Revises: 080a2a306daf
Create Date: 2026-12-18 23:40:34.122459

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa



revision: str = 'f978ace00020'
down_revision: Union[str, None] = '080a2a306daf'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "knowledge_documents",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("document_name", sa.String(length=255), nullable=False),
        sa.Column("original_filename", sa.String(length=255), nullable=False),
        sa.Column("content_hash", sa.String(length=64), nullable=False),
        sa.Column("file_type", sa.String(length=10), nullable=False),
        sa.Column("file_size", sa.Integer(), nullable=False),
        sa.Column(
            "ingestion_status",
            sa.Enum(
                "pending",
                "processing",
                "completed",
                "failed",
                name="knowledge_document_status",
                native_enum=False,
            ),
            server_default="pending",
            nullable=False,
        ),
        sa.Column("active_version", sa.Integer(), nullable=True),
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
            "file_size > 0",
            name="ck_knowledge_documents_file_size",
        ),
        sa.CheckConstraint(
            "length(content_hash) = 64",
            name="ck_knowledge_documents_content_hash_length",
        ),
        sa.CheckConstraint(
            "file_type IN ('pdf', 'docx', 'txt')",
            name="ck_knowledge_documents_file_type",
        ),
        sa.CheckConstraint(
            "ingestion_status IN ('pending', 'processing', 'completed', 'failed')",
            name="ck_knowledge_documents_ingestion_status",
        ),
        sa.CheckConstraint(
            "active_version IS NULL OR active_version >= 1",
            name="ck_knowledge_documents_active_version",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_knowledge_documents")),
        sa.UniqueConstraint(
            "content_hash",
            name=op.f("uq_knowledge_documents_content_hash"),
        ),
    )
    op.create_index(
        "ix_knowledge_documents_status_updated_at",
        "knowledge_documents",
        ["ingestion_status", "updated_at"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(
        "ix_knowledge_documents_status_updated_at",
        table_name="knowledge_documents",
    )
    op.drop_table("knowledge_documents")
