import asyncio
import hashlib
from collections.abc import Sequence
from io import BytesIO

import pytest
from fastapi import UploadFile
from fastapi.testclient import TestClient
from qdrant_client import models
from sqlalchemy import event, select
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session as SQLAlchemySession
from sqlalchemy.orm import Session, sessionmaker

from app.dependencies.embeddings import get_embedding_service
from app.dependencies.qdrant import get_qdrant_store
from app.main import app
from app.models import KnowledgeDocument, KnowledgeDocumentStatus
from app.services.knowledge_base.embeddings import EmbeddingProviderError
from app.services.knowledge_base.ingestion import (
    DocumentAlreadyRegisteredError,
    DocumentRegistryError,
    KnowledgeDocumentIngestionService,
    stable_point_id,
)
from app.services.knowledge_base.qdrant_store import QdrantStoreError
from app.services.knowledge_base.uploads import PreparedUpload


class FakeEmbeddingService:
    def __init__(self) -> None:
        self.count_requests: list[str] = []
        self.embedding_requests: list[list[str]] = []
        self.embedding_error: Exception | None = None
        self.embedding_delay_seconds = 0.0

    async def count_tokens(self, text: str) -> int:
        self.count_requests.append(text)
        return len(text.split())

    async def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
        self.embedding_requests.append(list(texts))
        if self.embedding_error is not None:
            raise self.embedding_error
        if self.embedding_delay_seconds:
            await asyncio.sleep(self.embedding_delay_seconds)
        return [[1.0] + [0.0] * 767 for _ in texts]


class FakeQdrantStore:
    def __init__(self) -> None:
        self.points: dict[str, models.PointStruct] = {}
        self.upsert_error: Exception | None = None
        self.verify_error: Exception | None = None
        self.cleanup_error: Exception | None = None
        self.delete_calls: list[tuple[int, int]] = []
        self.events: list[str] = []

    async def upsert_points(
        self,
        points: Sequence[models.PointStruct],
    ) -> None:
        self.events.append("upsert")
        self.points.update({str(point.id): point for point in points})
        if self.upsert_error is not None:
            raise self.upsert_error

    async def verify_points(self, point_ids: Sequence[str]) -> None:
        if self.verify_error is not None:
            raise self.verify_error
        if not set(point_ids).issubset(self.points):
            raise QdrantStoreError("Qdrant did not confirm all requested points.")

    async def delete_document_version(
        self,
        *,
        document_id: int,
        version: int,
    ) -> None:
        self.events.append("delete")
        self.delete_calls.append((document_id, version))
        if self.cleanup_error is not None:
            raise self.cleanup_error
        self.points = {
            point_id: point
            for point_id, point in self.points.items()
            if not (
                point.payload
                and point.payload.get("document_id") == document_id
                and point.payload.get("version") == version
            )
        }


class BlockingCleanupQdrantStore(FakeQdrantStore):
    def __init__(
        self,
        started: asyncio.Event,
        release: asyncio.Event,
    ) -> None:
        super().__init__()
        self.started = started
        self.release = release

    async def delete_document_version(
        self,
        *,
        document_id: int,
        version: int,
    ) -> None:
        self.started.set()
        await self.release.wait()
        await super().delete_document_version(
            document_id=document_id,
            version=version,
        )


class CancellingQdrantStore(FakeQdrantStore):
    async def upsert_points(
        self,
        points: Sequence[models.PointStruct],
    ) -> None:
        await super().upsert_points(points)
        raise asyncio.CancelledError()


@pytest.fixture
def knowledge_services(
    client: TestClient,
) -> tuple[FakeEmbeddingService, FakeQdrantStore]:
    embeddings = FakeEmbeddingService()
    qdrant = FakeQdrantStore()

    async def override_embeddings() -> FakeEmbeddingService:
        return embeddings

    async def override_qdrant() -> FakeQdrantStore:
        return qdrant

    app.dependency_overrides[get_embedding_service] = override_embeddings
    app.dependency_overrides[get_qdrant_store] = override_qdrant
    try:
        yield embeddings, qdrant
    finally:
        app.dependency_overrides.pop(get_embedding_service, None)
        app.dependency_overrides.pop(get_qdrant_store, None)


def upload_text(
    client: TestClient,
    *,
    name: str = "policy.txt",
    content: bytes = b"Customers may return eligible items within thirty days.",
):
    return client.post(
        "/api/v1/knowledge/documents/upload",
        files={"file": (name, content, "text/plain")},
    )


def create_failed_document(
    session_factory: sessionmaker[Session],
    content: bytes,
) -> int:
    with session_factory() as session:
        document = KnowledgeDocument(
            document_name="Retry policy",
            original_filename="retry-policy.txt",
            content_hash=hashlib.sha256(content).hexdigest(),
            file_type="txt",
            file_size=len(content),
            ingestion_status=KnowledgeDocumentStatus.FAILED,
            active_version=None,
        )
        session.add(document)
        session.commit()
        return document.id


def test_upload_ingests_document_and_returns_metadata_only(
    client: TestClient,
    knowledge_services: tuple[FakeEmbeddingService, FakeQdrantStore],
) -> None:
    embeddings, qdrant = knowledge_services

    response = upload_text(client)

    assert response.status_code == 201
    body = response.json()
    assert body["ingestion_status"] == "completed"
    assert body["active_version"] == 1
    assert body["original_filename"] == "policy.txt"
    assert "content_hash" not in body
    assert "text" not in body
    assert len(embeddings.embedding_requests) == 1
    assert len(qdrant.points) == 1
    point = next(iter(qdrant.points.values()))
    assert point.payload is not None
    assert point.payload["document_id"] == body["id"]
    assert point.payload["version"] == 1
    assert point.payload["chunk_index"] == 0
    assert point.id == stable_point_id(body["id"], 1, 0)
    assert point.payload["text"] == "Customers may return eligible items within thirty days."
    assert point.payload["page_number"] is None


def test_duplicate_content_is_rejected_without_duplicate_vectors(
    client: TestClient,
    knowledge_services: tuple[FakeEmbeddingService, FakeQdrantStore],
) -> None:
    _, qdrant = knowledge_services

    first = upload_text(client)
    duplicate = upload_text(client, name="renamed.txt")

    assert first.status_code == 201
    assert duplicate.status_code == 409
    assert len(qdrant.points) == 1
    listed = client.get("/api/v1/knowledge/documents")
    assert listed.json()["total"] == 1


def test_failed_document_reuses_registry_row_and_cleans_vectors_before_retry(
    client: TestClient,
    session_factory: sessionmaker[Session],
    knowledge_services: tuple[FakeEmbeddingService, FakeQdrantStore],
) -> None:
    content = b"Customers may return eligible items within thirty days."
    document_id = create_failed_document(session_factory, content)
    embeddings, qdrant = knowledge_services
    old_point_id = stable_point_id(document_id, 1, 0)
    qdrant.points[old_point_id] = models.PointStruct(
        id=old_point_id,
        vector=[1.0] + [0.0] * 767,
        payload={"document_id": document_id, "version": 1},
    )
    qdrant.points["stale-extra-chunk"] = models.PointStruct(
        id="stale-extra-chunk",
        vector=[1.0] + [0.0] * 767,
        payload={"document_id": document_id, "version": 1},
    )

    response = upload_text(client, content=content)

    assert response.status_code == 201
    assert response.json()["id"] == document_id
    assert response.json()["ingestion_status"] == "completed"
    assert response.json()["active_version"] == 1
    assert qdrant.events == ["delete", "upsert"]
    assert qdrant.delete_calls == [(document_id, 1)]
    assert set(qdrant.points) == {old_point_id}
    assert len(embeddings.embedding_requests) == 1
    assert client.get("/api/v1/knowledge/documents").json()["total"] == 1


def test_failed_document_retry_stops_if_stale_vector_cleanup_fails(
    client: TestClient,
    session_factory: sessionmaker[Session],
    knowledge_services: tuple[FakeEmbeddingService, FakeQdrantStore],
) -> None:
    content = b"Customers may return eligible items within thirty days."
    document_id = create_failed_document(session_factory, content)
    embeddings, qdrant = knowledge_services
    qdrant.cleanup_error = QdrantStoreError("cleanup unavailable")

    response = upload_text(client, content=content)

    assert response.status_code == 503
    assert qdrant.delete_calls == [(document_id, 1)]
    assert qdrant.events == ["delete"]
    assert embeddings.embedding_requests == []
    documents = client.get("/api/v1/knowledge/documents").json()["items"]
    assert len(documents) == 1
    assert documents[0]["ingestion_status"] == "failed"


def test_only_one_concurrent_failed_document_retry_can_claim_the_row(
    session_factory: sessionmaker[Session],
) -> None:
    content = b"Customers may return eligible items within thirty days."
    document_id = create_failed_document(session_factory, content)

    async def compete_for_retry() -> None:
        started = asyncio.Event()
        release = asyncio.Event()
        qdrant = BlockingCleanupQdrantStore(started, release)
        with session_factory() as first_session, session_factory() as second_session:
            first = KnowledgeDocumentIngestionService(
                first_session,
                FakeEmbeddingService(),
                qdrant,
                max_upload_size_bytes=1000,
                chunk_size=100,
                chunk_overlap=10,
            )
            second = KnowledgeDocumentIngestionService(
                second_session,
                FakeEmbeddingService(),
                qdrant,
                max_upload_size_bytes=1000,
                chunk_size=100,
                chunk_overlap=10,
            )
            first_attempt = asyncio.create_task(
                first.ingest(
                    UploadFile(
                        filename="retry.txt",
                        file=BytesIO(content),
                    )
                )
            )
            await asyncio.wait_for(started.wait(), timeout=1)
            with pytest.raises(DocumentAlreadyRegisteredError):
                await second.ingest(
                    UploadFile(
                        filename="retry.txt",
                        file=BytesIO(content),
                    )
                )
            release.set()
            completed = await first_attempt
            assert completed.id == document_id
            assert completed.ingestion_status is KnowledgeDocumentStatus.COMPLETED

    asyncio.run(compete_for_retry())
    with session_factory() as session:
        assert session.query(KnowledgeDocument).count() == 1


def test_ambiguous_retry_claim_error_does_not_reopen_a_claimed_document(
    session_factory: sessionmaker[Session],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    content = b"Customers may return eligible items within thirty days."
    document_id = create_failed_document(session_factory, content)

    with session_factory() as session:
        service = KnowledgeDocumentIngestionService(
            session,
            FakeEmbeddingService(),
            FakeQdrantStore(),
            max_upload_size_bytes=1000,
            chunk_size=100,
            chunk_overlap=10,
        )
        execute = session.execute

        def commit_then_raise(statement, *args, **kwargs):
            result = execute(statement, *args, **kwargs)
            if getattr(statement, "is_update", False):
                session.commit()
                raise OperationalError(
                    "retry claim",
                    {},
                    RuntimeError("simulated lost database acknowledgement"),
                )
            return result

        monkeypatch.setattr(session, "execute", commit_then_raise)
        with pytest.raises(DocumentRegistryError):
            service._create_or_claim_record(
                PreparedUpload(
                    filename="retry-policy.txt",
                    file_type="txt",
                    file_size=len(content),
                    content_hash=hashlib.sha256(content).hexdigest(),
                    stream=BytesIO(content),
                )
            )

    with session_factory() as session:
        document = session.get(KnowledgeDocument, document_id)
        assert document is not None
        assert document.ingestion_status is KnowledgeDocumentStatus.PROCESSING


def test_invalid_uploads_are_rejected_and_empty_extractions_are_failed(
    client: TestClient,
    knowledge_services: tuple[FakeEmbeddingService, FakeQdrantStore],
) -> None:
    unsupported = upload_text(client, name="policy.csv")
    bad_signature = upload_text(client, name="policy.pdf", content=b"not a PDF")
    empty_text = upload_text(client, content=b" \n\t ")

    assert unsupported.status_code == 415
    assert bad_signature.status_code == 422
    assert empty_text.status_code == 422
    documents = client.get("/api/v1/knowledge/documents").json()["items"]
    assert len(documents) == 1
    assert documents[0]["ingestion_status"] == "failed"


def test_embedding_failure_marks_registry_failed(
    client: TestClient,
    knowledge_services: tuple[FakeEmbeddingService, FakeQdrantStore],
) -> None:
    embeddings, qdrant = knowledge_services
    embeddings.embedding_error = EmbeddingProviderError("private provider detail")

    response = upload_text(client)

    assert response.status_code == 502
    documents = client.get("/api/v1/knowledge/documents").json()["items"]
    assert documents[0]["ingestion_status"] == "failed"
    assert qdrant.points == {}
    assert "private provider detail" not in response.text


def test_partial_qdrant_write_is_compensated_and_document_failed(
    client: TestClient,
    knowledge_services: tuple[FakeEmbeddingService, FakeQdrantStore],
) -> None:
    _, qdrant = knowledge_services
    qdrant.upsert_error = QdrantStoreError("private Qdrant detail")

    response = upload_text(client)

    assert response.status_code == 503
    assert len(qdrant.delete_calls) == 1
    assert qdrant.points == {}
    documents = client.get("/api/v1/knowledge/documents").json()["items"]
    assert documents[0]["ingestion_status"] == "failed"
    assert "private Qdrant detail" not in response.text


def test_missing_qdrant_points_prevent_completion_and_trigger_cleanup(
    client: TestClient,
    knowledge_services: tuple[FakeEmbeddingService, FakeQdrantStore],
) -> None:
    _, qdrant = knowledge_services
    qdrant.verify_error = QdrantStoreError("verification failed")

    response = upload_text(client)

    assert response.status_code == 503
    assert len(qdrant.delete_calls) == 1
    assert qdrant.points == {}
    documents = client.get("/api/v1/knowledge/documents").json()["items"]
    assert documents[0]["ingestion_status"] == "failed"


def test_cleanup_failure_does_not_hide_original_storage_error(
    client: TestClient,
    knowledge_services: tuple[FakeEmbeddingService, FakeQdrantStore],
) -> None:
    _, qdrant = knowledge_services
    qdrant.upsert_error = QdrantStoreError("upsert failed")
    qdrant.cleanup_error = QdrantStoreError("cleanup failed")

    response = upload_text(client)

    assert response.status_code == 503
    assert len(qdrant.delete_calls) == 1
    assert "upsert failed" not in response.text
    assert "cleanup failed" not in response.text
    documents = client.get("/api/v1/knowledge/documents").json()["items"]
    assert documents[0]["ingestion_status"] == "failed"


def test_upload_size_limit_is_enforced(
    client: TestClient,
    knowledge_services: tuple[FakeEmbeddingService, FakeQdrantStore],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.core.config import settings

    monkeypatch.setattr(settings, "rag_max_upload_size_bytes", 4)
    response = upload_text(client, content=b"too large")

    assert response.status_code == 413
    assert client.get("/api/v1/knowledge/documents").json()["total"] == 0


def test_overall_ingestion_timeout_marks_record_failed(
    client: TestClient,
    knowledge_services: tuple[FakeEmbeddingService, FakeQdrantStore],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.core.config import settings

    embeddings, qdrant = knowledge_services
    embeddings.embedding_delay_seconds = 0.1
    monkeypatch.setattr(settings, "rag_ingestion_timeout_seconds", 0.01)

    response = upload_text(client)

    assert response.status_code == 504
    documents = client.get("/api/v1/knowledge/documents").json()["items"]
    assert documents[0]["ingestion_status"] == "failed"
    assert qdrant.points == {}


def test_database_failure_after_vector_write_triggers_compensation(
    client: TestClient,
    knowledge_services: tuple[FakeEmbeddingService, FakeQdrantStore],
) -> None:
    _, qdrant = knowledge_services
    commit_count = 0

    def fail_completed_commit(_session: SQLAlchemySession) -> None:
        nonlocal commit_count
        commit_count += 1
        if commit_count == 3:
            raise OperationalError(
                "commit",
                {},
                RuntimeError("database unavailable"),
            )

    event.listen(SQLAlchemySession, "before_commit", fail_completed_commit)
    try:
        response = upload_text(client)
    finally:
        event.remove(SQLAlchemySession, "before_commit", fail_completed_commit)

    assert response.status_code == 500
    assert len(qdrant.delete_calls) == 1
    assert qdrant.points == {}
    documents = client.get("/api/v1/knowledge/documents").json()["items"]
    assert documents[0]["ingestion_status"] == "failed"


def test_cancelled_ingestion_compensates_partial_vector_write(
    session_factory: sessionmaker[Session],
) -> None:
    qdrant = CancellingQdrantStore()
    with session_factory() as session:
        service = KnowledgeDocumentIngestionService(
            session,
            FakeEmbeddingService(),
            qdrant,
            max_upload_size_bytes=1000,
            chunk_size=100,
            chunk_overlap=10,
        )
        upload = UploadFile(
            filename="cancelled.txt",
            file=BytesIO(b"Customers may return eligible items within thirty days."),
        )
        with pytest.raises(asyncio.CancelledError):
            asyncio.run(service.ingest(upload))

        document = session.scalar(select(KnowledgeDocument))
        assert document is not None
        assert document.ingestion_status is KnowledgeDocumentStatus.FAILED
        assert qdrant.points == {}
        assert qdrant.delete_calls == [(document.id, 1)]


def test_document_listing_paginates_and_detail_hides_content(
    client: TestClient,
    session_factory: sessionmaker[Session],
) -> None:
    with session_factory() as session:
        for index in range(3):
            session.add(
                KnowledgeDocument(
                    document_name=f"Policy {index}",
                    original_filename=f"policy-{index}.txt",
                    content_hash=str(index) * 64,
                    file_type="txt",
                    file_size=20,
                    ingestion_status=KnowledgeDocumentStatus.COMPLETED,
                    active_version=1,
                )
            )
        session.commit()

    page = client.get("/api/v1/knowledge/documents?limit=1&offset=1")
    assert page.status_code == 200
    assert page.json()["total"] == 3
    assert len(page.json()["items"]) == 1

    document_id = page.json()["items"][0]["id"]
    detail = client.get(f"/api/v1/knowledge/documents/{document_id}")
    assert detail.status_code == 200
    assert "content_hash" not in detail.json()
    assert "text" not in detail.json()
    assert client.get("/api/v1/knowledge/documents/99999").status_code == 404


def test_document_listing_validates_pagination(client: TestClient) -> None:
    assert client.get("/api/v1/knowledge/documents?limit=0").status_code == 422
    assert client.get("/api/v1/knowledge/documents?limit=101").status_code == 422
    assert client.get("/api/v1/knowledge/documents?offset=-1").status_code == 422
