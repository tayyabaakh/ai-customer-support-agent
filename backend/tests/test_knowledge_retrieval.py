import hashlib
import logging
from collections.abc import Sequence

import pytest
from fastapi.testclient import TestClient
from qdrant_client import models
from sqlalchemy import event
from sqlalchemy.orm import Session, sessionmaker

from app.dependencies.embeddings import get_embedding_service
from app.dependencies.qdrant import get_qdrant_store
from app.main import app
from app.models import KnowledgeDocument, KnowledgeDocumentStatus
from app.services.knowledge_base.embeddings import EmbeddingProviderError
from app.services.knowledge_base.qdrant_store import QdrantStoreError


class FakeEmbeddingService:
    def __init__(self) -> None:
        self.queries: list[str] = []
        self.error: Exception | None = None
        self.vector = [1.0] + [0.0] * 767

    async def embed_query(self, query: str) -> list[float]:
        self.queries.append(query)
        if self.error is not None:
            raise self.error
        return self.vector


class FakeQdrantStore:
    def __init__(self) -> None:
        self.points: list[models.ScoredPoint] = []
        self.error: Exception | None = None
        self.search_calls: list[dict[str, object]] = []

    async def search_similar(
        self,
        query_vector: Sequence[float],
        *,
        limit: int,
        query_filter: models.Filter | None = None,
    ) -> list[models.ScoredPoint]:
        self.search_calls.append(
            {
                "query_vector": list(query_vector),
                "limit": limit,
                "query_filter": query_filter,
            }
        )
        if self.error is not None:
            raise self.error
        return self.points


@pytest.fixture
def retrieval_services(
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


def create_document(
    session_factory: sessionmaker[Session],
    *,
    name: str,
    status: KnowledgeDocumentStatus,
    active_version: int | None,
) -> int:
    with session_factory() as session:
        document = KnowledgeDocument(
            document_name=name,
            original_filename=f"{name}.txt",
            content_hash=hashlib.sha256(name.encode()).hexdigest(),
            file_type="txt",
            file_size=20,
            ingestion_status=status,
            active_version=active_version,
        )
        session.add(document)
        session.commit()
        return document.id


def make_point(
    document_id: int,
    version: int,
    *,
    text: str,
    chunk_index: int = 0,
    score: float = 0.9,
) -> models.ScoredPoint:
    return models.ScoredPoint(
        id=f"{document_id}-{version}-{chunk_index}",
        version=1,
        score=score,
        payload={
            "document_id": document_id,
            "version": version,
            "chunk_index": chunk_index,
            "document_name": "untrusted Qdrant title",
            "original_filename": "untrusted.txt",
            "text": text,
            "page_number": 2,
            "source_metadata": {
                "page_numbers": [2],
                "sources": [{"source_type": "pdf_page", "block_index": 0}],
            },
        },
    )


def test_search_uses_query_embedding_and_returns_active_attributed_results(
    client: TestClient,
    session_factory: sessionmaker[Session],
    retrieval_services: tuple[FakeEmbeddingService, FakeQdrantStore],
) -> None:
    active_id = create_document(
        session_factory,
        name="Returns policy",
        status=KnowledgeDocumentStatus.COMPLETED,
        active_version=2,
    )
    second_active_id = create_document(
        session_factory,
        name="Shipping policy",
        status=KnowledgeDocumentStatus.COMPLETED,
        active_version=1,
    )
    retired_id = create_document(
        session_factory,
        name="Pending policy",
        status=KnowledgeDocumentStatus.PENDING,
        active_version=1,
    )
    embeddings, qdrant = retrieval_services
    current_point = make_point(
        active_id,
        2,
        text="Current return rules.",
        score=0.95,
    )
    assert current_point.payload is not None
    current_point.payload["source_metadata"]["internal_note"] = "do not expose"
    qdrant.points = [
        current_point,
        make_point(second_active_id, 1, text="Shipping details.", score=0.85),
        make_point(active_id, 1, text="Obsolete return rules.", score=0.99),
        make_point(retired_id, 1, text="Unpublished return rules.", score=0.98),
    ]

    response = client.post(
        "/api/v1/knowledge/search",
        json={"query": "  return window?  ", "limit": 4},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["query"] == "return window?"
    assert body["number_of_results"] == 2
    result = body["results"][0]
    assert result == {
        "document_id": active_id,
        "document_name": "Returns policy",
        "original_filename": "Returns policy.txt",
        "chunk_index": 0,
        "text": "Current return rules.",
        "score": 0.95,
        "page_number": 2,
        "page_numbers": [2],
        "source_metadata": {
            "page_numbers": [2],
            "sources": [{"source_type": "pdf_page", "block_index": 0}],
        },
    }
    assert body["results"][1]["document_id"] == second_active_id
    assert body["results"][1]["text"] == "Shipping details."
    assert body["results"][1]["score"] == 0.85
    assert "internal_note" not in body["results"][0]["source_metadata"]
    assert embeddings.queries == ["return window?"]
    assert len(qdrant.search_calls) == 1
    assert qdrant.search_calls[0]["query_vector"] == embeddings.vector
    assert qdrant.search_calls[0]["limit"] == 4
    active_filter = qdrant.search_calls[0]["query_filter"]
    assert isinstance(active_filter, models.Filter)
    assert len(active_filter.should) == 2
    active_pairs = {
        tuple(condition.match.value for condition in pair_filter.must)
        for pair_filter in active_filter.should
        if isinstance(pair_filter, models.Filter)
    }
    assert active_pairs == {(active_id, 2), (second_active_id, 1)}


def test_search_diagnostics_exclude_query_and_passage_text(
    client: TestClient,
    session_factory: sessionmaker[Session],
    retrieval_services: tuple[FakeEmbeddingService, FakeQdrantStore],
    caplog: pytest.LogCaptureFixture,
) -> None:
    active_id = create_document(
        session_factory,
        name="Diagnostic policy",
        status=KnowledgeDocumentStatus.COMPLETED,
        active_version=1,
    )
    _, qdrant = retrieval_services
    qdrant.points = [
        make_point(active_id, 1, text="private diagnostic passage")
    ]

    with caplog.at_level(logging.INFO):
        response = client.post(
            "/api/v1/knowledge/search",
            json={"query": "private diagnostic query"},
        )

    assert response.status_code == 200
    assert "operation=knowledge_search_request event=received" in caplog.text
    assert "operation=knowledge_active_document_lookup event=started" in caplog.text
    assert (
        "operation=knowledge_active_document_lookup event=completed "
        "active_document_count=1"
    ) in caplog.text
    assert "private diagnostic query" not in caplog.text
    assert "private diagnostic passage" not in caplog.text


def test_only_completed_documents_with_active_versions_are_searched(
    client: TestClient,
    session_factory: sessionmaker[Session],
    retrieval_services: tuple[FakeEmbeddingService, FakeQdrantStore],
) -> None:
    eligible_id = create_document(
        session_factory,
        name="Eligible",
        status=KnowledgeDocumentStatus.COMPLETED,
        active_version=3,
    )
    excluded = [
        create_document(
            session_factory,
            name=f"Excluded {status.value}",
            status=status,
            active_version=1,
        )
        for status in (
            KnowledgeDocumentStatus.PENDING,
            KnowledgeDocumentStatus.PROCESSING,
            KnowledgeDocumentStatus.FAILED,
        )
    ]
    create_document(
        session_factory,
        name="No active version",
        status=KnowledgeDocumentStatus.COMPLETED,
        active_version=None,
    )
    _, qdrant = retrieval_services
    qdrant.points = [
        make_point(eligible_id, 2, text="Old version."),
        make_point(eligible_id, 3, text="Active version."),
        *(make_point(document_id, 1, text="Not completed.") for document_id in excluded),
    ]

    response = client.post(
        "/api/v1/knowledge/search",
        json={"query": "eligible"},
    )

    assert response.status_code == 200
    assert [result["text"] for result in response.json()["results"]] == [
        "Active version."
    ]
    active_filter = qdrant.search_calls[0]["query_filter"]
    assert isinstance(active_filter, models.Filter)
    assert len(active_filter.should) == 1


def test_no_active_documents_returns_empty_without_embedding_or_qdrant_search(
    client: TestClient,
    session_factory: sessionmaker[Session],
    retrieval_services: tuple[FakeEmbeddingService, FakeQdrantStore],
) -> None:
    create_document(
        session_factory,
        name="Still processing",
        status=KnowledgeDocumentStatus.PROCESSING,
        active_version=None,
    )
    embeddings, qdrant = retrieval_services

    response = client.post(
        "/api/v1/knowledge/search",
        json={"query": "return policy"},
    )

    assert response.status_code == 200
    assert response.json() == {
        "query": "return policy",
        "number_of_results": 0,
        "results": [],
    }
    assert embeddings.queries == []
    assert qdrant.search_calls == []


@pytest.mark.parametrize(
    ("body", "expected_status"),
    [
        ({"query": "   "}, 422),
        ({"query": "x" * 2001}, 422),
        ({"query": "policy", "limit": 0}, 422),
        ({"query": "policy", "limit": 21}, 422),
    ],
)
def test_invalid_query_and_result_limits_are_rejected(
    client: TestClient,
    retrieval_services: tuple[FakeEmbeddingService, FakeQdrantStore],
    body: dict[str, object],
    expected_status: int,
) -> None:
    response = client.post("/api/v1/knowledge/search", json=body)

    assert response.status_code == expected_status


def test_default_result_limit_uses_configured_top_k(
    client: TestClient,
    session_factory: sessionmaker[Session],
    retrieval_services: tuple[FakeEmbeddingService, FakeQdrantStore],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.core.config import settings

    monkeypatch.setattr(settings, "rag_retrieval_top_k", 7)
    create_document(
        session_factory,
        name="Active policy",
        status=KnowledgeDocumentStatus.COMPLETED,
        active_version=1,
    )
    _, qdrant = retrieval_services

    response = client.post(
        "/api/v1/knowledge/search",
        json={"query": "policy"},
    )

    assert response.status_code == 200
    assert qdrant.search_calls[0]["limit"] == 7


@pytest.mark.parametrize(
    ("embedding_error", "qdrant_error", "expected_status"),
    [
        (EmbeddingProviderError("provider unavailable"), None, 502),
        (None, QdrantStoreError("search unavailable"), 503),
    ],
)
def test_service_failures_return_safe_error_responses(
    client: TestClient,
    session_factory: sessionmaker[Session],
    retrieval_services: tuple[FakeEmbeddingService, FakeQdrantStore],
    embedding_error: Exception | None,
    qdrant_error: Exception | None,
    expected_status: int,
) -> None:
    create_document(
        session_factory,
        name="Active policy",
        status=KnowledgeDocumentStatus.COMPLETED,
        active_version=1,
    )
    embeddings, qdrant = retrieval_services
    embeddings.error = embedding_error
    qdrant.error = qdrant_error

    response = client.post(
        "/api/v1/knowledge/search",
        json={"query": "policy"},
    )

    assert response.status_code == expected_status
    assert "unavailable" in response.json()["detail"].lower()
    assert "provider unavailable" not in response.text
    assert "search unavailable" not in response.text


def test_invalid_qdrant_result_metadata_is_not_returned_as_a_passage(
    client: TestClient,
    session_factory: sessionmaker[Session],
    retrieval_services: tuple[FakeEmbeddingService, FakeQdrantStore],
) -> None:
    active_id = create_document(
        session_factory,
        name="Active policy",
        status=KnowledgeDocumentStatus.COMPLETED,
        active_version=1,
    )
    _, qdrant = retrieval_services
    invalid_point = make_point(active_id, 1, text="Sensitive passage.")
    assert invalid_point.payload is not None
    invalid_point.payload["source_metadata"]["page_numbers"] = ["invalid"]
    qdrant.points = [invalid_point]

    response = client.post(
        "/api/v1/knowledge/search",
        json={"query": "policy"},
    )

    assert response.status_code == 502
    assert response.json()["detail"] == "Knowledge search returned invalid results."
    assert "Sensitive passage." not in response.text


@pytest.mark.parametrize(
    ("dependency", "error", "expected_status", "safe_detail"),
    [
        (
            get_embedding_service,
            EmbeddingProviderError("secret provider detail"),
            502,
            "Embedding service is unavailable.",
        ),
        (
            get_qdrant_store,
            QdrantStoreError("secret Qdrant detail"),
            503,
            "Knowledge vector service is unavailable.",
        ),
    ],
)
def test_dependency_initialization_failures_are_safe(
    client: TestClient,
    retrieval_services: tuple[FakeEmbeddingService, FakeQdrantStore],
    caplog: pytest.LogCaptureFixture,
    dependency,
    error: Exception,
    expected_status: int,
    safe_detail: str,
) -> None:
    async def fail_dependency():
        raise error

    app.dependency_overrides[dependency] = fail_dependency
    try:
        with caplog.at_level(logging.INFO):
            response = client.post(
                "/api/v1/knowledge/search",
                json={"query": "policy"},
            )
    finally:
        app.dependency_overrides.pop(dependency, None)

    assert response.status_code == expected_status
    assert response.json()["detail"] == safe_detail
    assert "operation=knowledge_search_request event=received" in caplog.text
    assert "secret" not in response.text


def test_registry_is_read_once_not_once_per_vector(
    client: TestClient,
    session_factory: sessionmaker[Session],
    retrieval_services: tuple[FakeEmbeddingService, FakeQdrantStore],
) -> None:
    active_id = create_document(
        session_factory,
        name="Active policy",
        status=KnowledgeDocumentStatus.COMPLETED,
        active_version=1,
    )
    _, qdrant = retrieval_services
    qdrant.points = [
        make_point(active_id, 1, text=f"Passage {index}", chunk_index=index)
        for index in range(10)
    ]
    engine = session_factory.kw["bind"]
    select_count = 0

    def count_selects(_conn, _cursor, statement, _parameters, _context, _many):
        nonlocal select_count
        if statement.lstrip().upper().startswith("SELECT"):
            select_count += 1

    event.listen(engine, "before_cursor_execute", count_selects)
    try:
        response = client.post(
            "/api/v1/knowledge/search",
            json={"query": "policy", "limit": 10},
        )
    finally:
        event.remove(engine, "before_cursor_execute", count_selects)

    assert response.status_code == 200
    assert response.json()["number_of_results"] == 10
    assert select_count == 1
