from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Index,
    Integer,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class IdempotencyRecord(Base):
    __tablename__ = "idempotency_records"
    __table_args__ = (
        UniqueConstraint(
            "operation",
            "resource_scope",
            "key_hash",
            name="uq_idempotency_records_scope_key",
        ),
        CheckConstraint(
            "length(key_hash) = 64",
            name="ck_idempotency_records_key_hash_length",
        ),
        CheckConstraint(
            "length(request_hash) = 64",
            name="ck_idempotency_records_request_hash_length",
        ),
        CheckConstraint(
            "(result_type IS NULL AND result_id IS NULL) OR "
            "(result_type IS NOT NULL AND result_id IS NOT NULL)",
            name="ck_idempotency_records_result_reference",
        ),
        CheckConstraint(
            "result_type IS NULL OR "
            "result_type IN ('ticket', 'classification', 'draft')",
            name="ck_idempotency_records_result_type",
        ),
        Index(
            "ix_idempotency_records_created_at",
            "created_at",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    operation: Mapped[str] = mapped_column(String(64), nullable=False)
    resource_scope: Mapped[str] = mapped_column(String(128), nullable=False)
    key_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    request_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    result_type: Mapped[str | None] = mapped_column(String(32), nullable=True)
    result_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
