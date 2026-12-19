import pytest
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from app.models import Base, KnowledgeDocument, KnowledgeDocumentStatus


def create_document(
    session_factory: sessionmaker[Session],
    *,
    content_hash: str = "a" * 64,
    file_size: int = 128,
) -> KnowledgeDocument:
    with session_factory() as session:
        document = KnowledgeDocument(
            document_name="Return policy",
            original_filename="returns.pdf",
            content_hash=content_hash,
            file_type="pdf",
            file_size=file_size,
        )
        session.add(document)
        session.commit()
        session.refresh(document)
        session.expunge(document)
        return document


def test_knowledge_document_is_registered_and_uses_registry_fields(
    session_factory: sessionmaker[Session],
) -> None:
    assert "knowledge_documents" in Base.metadata.tables
    document = create_document(session_factory)

    assert document.id > 0
    assert document.ingestion_status is KnowledgeDocumentStatus.PENDING
    assert document.active_version is None
    assert document.created_at is not None
    assert document.updated_at is not None


def test_content_hash_is_unique(
    session_factory: sessionmaker[Session],
) -> None:
    create_document(session_factory)
    with session_factory() as session:
        session.add(
            KnowledgeDocument(
                document_name="Duplicate policy",
                original_filename="duplicate.pdf",
                content_hash="a" * 64,
                file_type="pdf",
                file_size=128,
            )
        )
        with pytest.raises(IntegrityError):
            session.commit()
        session.rollback()


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("file_size", 0),
        ("file_size", -1),
        ("file_type", "csv"),
        ("ingestion_status", "invalid"),
        ("active_version", 0),
        ("content_hash", "not-a-sha256-hash"),
    ],
)
def test_registry_constraints_reject_invalid_values(
    session_factory: sessionmaker[Session],
    field: str,
    value: object,
) -> None:
    values: dict[str, object] = {
        "document_name": "Invalid document",
        "original_filename": "invalid.pdf",
        "content_hash": "b" * 64,
        "file_type": "pdf",
        "file_size": 128,
    }
    values[field] = value
    if field == "active_version":
        values["active_version"] = value

    with session_factory() as session:
        session.add(KnowledgeDocument(**values))
        with pytest.raises(IntegrityError):
            session.commit()
        session.rollback()


def test_registry_status_values_are_persisted_as_strings(
    session_factory: sessionmaker[Session],
) -> None:
    with session_factory() as session:
        document = KnowledgeDocument(
            document_name="Processing policy",
            original_filename="processing.txt",
            content_hash="c" * 64,
            file_type="txt",
            file_size=64,
            ingestion_status=KnowledgeDocumentStatus.PROCESSING,
            active_version=1,
        )
        session.add(document)
        session.commit()
        document_id = document.id

    with session_factory() as session:
        stored = session.get(KnowledgeDocument, document_id)

    assert stored is not None
    assert stored.ingestion_status is KnowledgeDocumentStatus.PROCESSING
