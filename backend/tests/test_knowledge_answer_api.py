import hashlib
import logging
from collections.abc import Sequence

import pytest
from fastapi.testclient import TestClient
from qdrant_client import models
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from app.dependencies.answer_generation import get_answer_generation_service
from app.dependencies.database import get_db
from app.dependencies.embeddings import get_embedding_service
from app.dependencies.qdrant import get_qdrant_store
from app.main import app
from app.models import KnowledgeDocument, KnowledgeDocumentStatus
from app.schemas.knowledge_search import KnowledgeSearchResult
from app.services.knowledge_base.answer_generation import (
    INSUFFICIENT_INFORMATION_ANSWER,
    AnswerGenerationProviderError,
    AnswerGenerationResponseError,
    AnswerGenerationTimeoutError,
    GeneratedAnswer,
)
from app.services.knowledge_base.embeddings import EmbeddingProviderError
from app.services.knowledge_base.qdrant_store import QdrantStoreError


class FakeEmbeddingService:
    def __init__(self) -> None:
        self.queries: list[str] = []
        self.error: Exception | None = None

    async def embed_query(self, query: str) -> list[float]:
        self.queries.append(query)
        if self.error is not None:
            raise self.error
        return [1.0] + [0.0] * 767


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
        return self.points[:limit]


class FakeAnswerGenerationService:
    def __init__(self) -> None:
        self.calls: list[dict[str, object]] = []
        self.answer = GeneratedAnswer(
            answerable=True,
            answer="Customers can request a refund within 14 days of purchase.",
        )
        self.error: Exception | None = None

    async def generate_answer(
        self,
        query: str,
        passages: Sequence[KnowledgeSearchResult],
    ) -> GeneratedAnswer:
        self.calls.append({"query": query, "passages": list(passages)})
        if self.error is not None:
            raise self.error
        return self.answer


@pytest.fixture
def answer_services(
    client: TestClient,
) -> tuple[
    FakeEmbeddingService,
    FakeQdrantStore,
    FakeAnswerGenerationService,
]:
    embeddings = FakeEmbeddingService()
    qdrant = FakeQdrantStore()
    answer_generation = FakeAnswerGenerationService()

    async def override_embeddings() -> FakeEmbeddingService:
        return embeddings

    async def override_qdrant() -> FakeQdrantStore:
        return qdrant

    async def override_answer_generation() -> FakeAnswerGenerationService:
        return answer_generation

    app.dependency_overrides[get_embedding_service] = override_embeddings
    app.dependency_overrides[get_qdrant_store] = override_qdrant
    app.dependency_overrides[
        get_answer_generation_service
    ] = override_answer_generation
    try:
        yield embeddings, qdrant, answer_generation
    finally:
        app.dependency_overrides.pop(get_embedding_service, None)
        app.dependency_overrides.pop(get_qdrant_store, None)
        app.dependency_overrides.pop(get_answer_generation_service, None)


def create_document(
    session_factory: sessionmaker[Session],
    *,
    name: str = "Refund policy",
    status: KnowledgeDocumentStatus = KnowledgeDocumentStatus.COMPLETED,
    active_version: int | None = 1,
) -> int:
    with session_factory() as session:
        document = KnowledgeDocument(
            document_name=name,
            original_filename="refund-policy.pdf",
            content_hash=hashlib.sha256(name.encode()).hexdigest(),
            file_type="pdf",
            file_size=128,
            ingestion_status=status,
            active_version=active_version,
        )
        session.add(document)
        session.commit()
        return document.id


def make_point(
    document_id: int,
    *,
    text: str,
    chunk_index: int = 0,
    score: float = 0.93,
) -> models.ScoredPoint:
    return models.ScoredPoint(
        id=f"{document_id}-1-{chunk_index}-{score}",
        version=1,
        score=score,
        payload={
            "document_id": document_id,
            "version": 1,
            "chunk_index": chunk_index,
            "document_name": "invented Qdrant name",
            "original_filename": "invented.txt",
            "text": text,
            "page_number": 3,
            "source_metadata": {
                "page_numbers": [3],
                "sources": [{"source_type": "pdf_page", "block_index": 1}],
            },
        },
    )


def test_answer_endpoint_returns_grounded_answer_and_registry_sources(
    client: TestClient,
    session_factory: sessionmaker[Session],
    answer_services: tuple[
        FakeEmbeddingService,
        FakeQdrantStore,
        FakeAnswerGenerationService,
    ],
    caplog: pytest.LogCaptureFixture,
) -> None:
    document_id = create_document(session_factory)
    embeddings, qdrant, answer_generation = answer_services
    evidence = "Customers can request a refund within 14 days of purchase."
    qdrant.points = [
        make_point(document_id, text=evidence, chunk_index=4, score=0.90),
        make_point(document_id, text=evidence, chunk_index=4, score=0.95),
    ]

    with caplog.at_level(logging.INFO):
        response = client.post(
            "/api/v1/knowledge/answer",
            json={"query": "Can I request a refund?", "number_of_results": 5},
        )

    assert response.status_code == 200
    body = response.json()
    assert body["query"] == "Can I request a refund?"
    assert body["answer"] == answer_generation.answer.answer
    assert body["answerable"] is True
    assert body["number_of_results"] == 1
    assert body["sources"] == [
        {
            "document_id": document_id,
            "document_name": "Refund policy",
            "original_filename": "refund-policy.pdf",
            "chunk_index": 4,
            "page_number": 3,
            "page_numbers": [3],
            "score": 0.95,
        }
    ]
    assert embeddings.queries == ["Can I request a refund?"]
    assert answer_generation.calls[0]["query"] == "Can I request a refund?"
    assert answer_generation.calls[0]["passages"][0].text == evidence
    assert "operation=knowledge_answer_request event=received" in caplog.text
    assert "Can I request a refund?" not in caplog.text
    assert evidence not in caplog.text


def test_no_active_documents_abstains_without_gemini_generation(
    client: TestClient,
    session_factory: sessionmaker[Session],
    answer_services: tuple[
        FakeEmbeddingService,
        FakeQdrantStore,
        FakeAnswerGenerationService,
    ],
) -> None:
    create_document(
        session_factory,
        status=KnowledgeDocumentStatus.PROCESSING,
        active_version=None,
    )
    embeddings, qdrant, answer_generation = answer_services

    response = client.post(
        "/api/v1/knowledge/answer",
        json={"query": "What is the refund policy?"},
    )

    assert response.status_code == 200
    assert response.json() == {
        "query": "What is the refund policy?",
        "answer": INSUFFICIENT_INFORMATION_ANSWER,
        "answerable": False,
        "number_of_results": 0,
        "sources": [],
    }
    assert embeddings.queries == []
    assert qdrant.search_calls == []
    assert answer_generation.calls == []


def test_no_retrieved_passages_abstains_without_gemini_generation(
    client: TestClient,
    session_factory: sessionmaker[Session],
    answer_services: tuple[
        FakeEmbeddingService,
        FakeQdrantStore,
        FakeAnswerGenerationService,
    ],
) -> None:
    create_document(session_factory)
    embeddings, qdrant, answer_generation = answer_services

    response = client.post(
        "/api/v1/knowledge/answer",
        json={"query": "What is the refund policy?"},
    )

    assert response.status_code == 200
    assert response.json()["answer"] == INSUFFICIENT_INFORMATION_ANSWER
    assert response.json()["answerable"] is False
    assert answer_generation.calls == []
    assert embeddings.queries == ["What is the refund policy?"]
    assert len(qdrant.search_calls) == 1


@pytest.mark.parametrize(
    "answer_text",
    [
        "I cannot find sufficient information in the available documentation.",
        "The documents contain conflicting refund rules.",
        "The retrieved passages are unrelated to the question.",
    ],
)
def test_insufficient_irrelevant_or_conflicting_evidence_abstains(
    client: TestClient,
    session_factory: sessionmaker[Session],
    answer_services: tuple[
        FakeEmbeddingService,
        FakeQdrantStore,
        FakeAnswerGenerationService,
    ],
    answer_text: str,
) -> None:
    document_id = create_document(session_factory)
    _, qdrant, answer_generation = answer_services
    qdrant.points = [
        make_point(document_id, text="Refunds may be requested within 14 days.")
    ]
    answer_generation.answer = GeneratedAnswer(
        answerable=False,
        answer=answer_text,
    )

    response = client.post(
        "/api/v1/knowledge/answer",
        json={"query": "Is a refund possible after 90 days?"},
    )

    assert response.status_code == 200
    assert response.json()["answerable"] is False
    assert response.json()["answer"] == INSUFFICIENT_INFORMATION_ANSWER
    assert response.json()["sources"][0]["document_id"] == document_id


@pytest.mark.parametrize(
    ("error", "expected_status", "safe_detail"),
    [
        (
            AnswerGenerationTimeoutError("secret timeout detail"),
            504,
            "Knowledge answer generation timed out.",
        ),
        (
            AnswerGenerationProviderError("secret provider detail"),
            502,
            "Knowledge answer generation is unavailable.",
        ),
        (
            AnswerGenerationResponseError("secret malformed output"),
            502,
            "Knowledge answer generation is unavailable.",
        ),
        (
            EmbeddingProviderError("secret embedding detail"),
            502,
            "Knowledge query embedding is unavailable.",
        ),
        (
            QdrantStoreError("secret Qdrant detail"),
            503,
            "Knowledge search is unavailable.",
        ),
        (
            RuntimeError("secret unexpected service failure"),
            500,
            "Knowledge answer generation failed.",
        ),
    ],
)
def test_provider_and_qdrant_errors_have_safe_api_responses(
    client: TestClient,
    session_factory: sessionmaker[Session],
    answer_services: tuple[
        FakeEmbeddingService,
        FakeQdrantStore,
        FakeAnswerGenerationService,
    ],
    error: Exception,
    expected_status: int,
    safe_detail: str,
) -> None:
    document_id = create_document(session_factory)
    embeddings, qdrant, answer_generation = answer_services
    qdrant.points = [make_point(document_id, text="Refunds are available within 14 days.")]
    if isinstance(error, EmbeddingProviderError):
        embeddings.error = error
    elif isinstance(error, QdrantStoreError):
        qdrant.error = error
    else:
        answer_generation.error = error

    response = client.post(
        "/api/v1/knowledge/answer",
        json={"query": "What is the refund period?"},
    )

    assert response.status_code == expected_status
    assert response.json()["detail"] == safe_detail
    assert "secret" not in response.text


@pytest.mark.parametrize(
    "body",
    [
        {"query": "   "},
        {"query": "x" * 2001},
        {"query": "refund", "number_of_results": 0},
        {"query": "refund", "number_of_results": 21},
        {"query": "refund", "unknown": "field"},
    ],
)
def test_answer_endpoint_validates_request(
    client: TestClient,
    answer_services: tuple[
        FakeEmbeddingService,
        FakeQdrantStore,
        FakeAnswerGenerationService,
    ],
    body: dict[str, object],
) -> None:
    response = client.post("/api/v1/knowledge/answer", json=body)

    assert response.status_code == 422


def test_database_failure_returns_safe_service_unavailable(
    client: TestClient,
    answer_services: tuple[
        FakeEmbeddingService,
        FakeQdrantStore,
        FakeAnswerGenerationService,
    ],
) -> None:
    class BrokenSession:
        def execute(self, *_args: object, **_kwargs: object) -> None:
            raise SQLAlchemyError("database-secret")

    previous_override = app.dependency_overrides[get_db]

    def failing_db():
        yield BrokenSession()

    app.dependency_overrides[get_db] = failing_db
    try:
        response = client.post(
            "/api/v1/knowledge/answer",
            json={"query": "What is the refund period?"},
        )
    finally:
        app.dependency_overrides[get_db] = previous_override

    assert response.status_code == 503
    assert response.json()["detail"] == "The knowledge registry is unavailable."
    assert "database-secret" not in response.text
