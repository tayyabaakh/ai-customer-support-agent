from enum import Enum

from sqlalchemy import CheckConstraint, Enum as SQLAlchemyEnum, Index, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin


class KnowledgeDocumentStatus(str, Enum):
    PENDING = "pending"
    PROCESSING = "processing"
    COMPLETED = "completed"
    FAILED = "failed"


class KnowledgeDocument(TimestampMixin, Base):
    __tablename__ = "knowledge_documents"
    __table_args__ = (
        CheckConstraint(
            "file_size > 0",
            name="ck_knowledge_documents_file_size",
        ),
        CheckConstraint(
            "length(content_hash) = 64",
            name="ck_knowledge_documents_content_hash_length",
        ),
        CheckConstraint(
            "file_type IN ('pdf', 'docx', 'txt')",
            name="ck_knowledge_documents_file_type",
        ),
        CheckConstraint(
            "ingestion_status IN ('pending', 'processing', 'completed', 'failed')",
            name="ck_knowledge_documents_ingestion_status",
        ),
        CheckConstraint(
            "active_version IS NULL OR active_version >= 1",
            name="ck_knowledge_documents_active_version",
        ),
        Index(
            "ix_knowledge_documents_status_updated_at",
            "ingestion_status",
            "updated_at",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    document_name: Mapped[str] = mapped_column(String(255), nullable=False)
    original_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    content_hash: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
        unique=True,
    )
    file_type: Mapped[str] = mapped_column(String(10), nullable=False)
    file_size: Mapped[int] = mapped_column(Integer, nullable=False)
    ingestion_status: Mapped[KnowledgeDocumentStatus] = mapped_column(
        SQLAlchemyEnum(
            KnowledgeDocumentStatus,
            name="knowledge_document_status",
            native_enum=False,
            values_callable=lambda enum_cls: [member.value for member in enum_cls],
        ),
        nullable=False,
        default=KnowledgeDocumentStatus.PENDING,
        server_default=KnowledgeDocumentStatus.PENDING.value,
    )
    active_version: Mapped[int | None] = mapped_column(Integer, nullable=True)
