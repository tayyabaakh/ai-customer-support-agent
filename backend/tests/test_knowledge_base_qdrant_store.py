import asyncio
import logging
from types import SimpleNamespace

import httpx
import pytest
from pydantic import SecretStr
from qdrant_client import models
from qdrant_client.http.exceptions import UnexpectedResponse

from app.dependencies import qdrant as qdrant_dependency
from app.services.knowledge_base.qdrant_store import (
    QdrantCollectionConfigurationError,
    QdrantConfigurationError,
    QdrantStore,
    QdrantStoreError,
)


class FakeQdrantClient:
    def __init__(
        self,
        *,
        exists: bool = False,
        vector_config: object | None = None,
    ) -> None:
        self.exists = exists
        self.vector_config = vector_config
        self.created_config: models.VectorParams | None = None
        self.get_collection_calls = 0
        self.upsert_batches: list[list[models.PointStruct]] = []
        self.stored_points: dict[str, object] = {}
        self.query: dict[str, object] | None = None
        self.query_error: Exception | None = None
        self.delete_request: dict[str, object] | None = None
        self.closed = False

    async def collection_exists(self, collection_name: str) -> bool:
        if isinstance(self.vector_config, Exception):
            raise self.vector_config
        return self.exists

    async def create_collection(
        self,
        *,
        collection_name: str,
        vectors_config: models.VectorParams,
    ) -> bool:
        self.exists = True
        self.created_config = vectors_config
        self.vector_config = vectors_config
        return True

    async def get_collection(self, collection_name: str) -> object:
        self.get_collection_calls += 1
        return SimpleNamespace(
            config=SimpleNamespace(
                params=SimpleNamespace(vectors=self.vector_config)
            )
        )

    async def upsert(
        self,
        *,
        collection_name: str,
        points: list[models.PointStruct],
        wait: bool,
    ) -> object:
        self.upsert_batches.append(points)
        self.stored_points.update({str(point.id): point for point in points})
        return SimpleNamespace()

    async def retrieve(
        self,
        *,
        collection_name: str,
        ids: list[str | int],
        with_payload: bool,
        with_vectors: bool,
    ) -> list[object]:
        return [
            SimpleNamespace(id=point_id)
            for point_id in ids
            if str(point_id) in self.stored_points
        ]

    async def query_points(
        self,
        *,
        collection_name: str,
        query: list[float],
        query_filter: models.Filter | None,
        limit: int,
        with_payload: bool,
    ) -> object:
        self.query = {
            "collection_name": collection_name,
            "query": query,
            "query_filter": query_filter,
            "limit": limit,
            "with_payload": with_payload,
        }
        if self.query_error is not None:
            raise self.query_error
        return SimpleNamespace(points=[])

    async def delete(
        self,
        *,
        collection_name: str,
        points_selector: models.FilterSelector,
        wait: bool,
    ) -> object:
        self.delete_request = {
            "collection_name": collection_name,
            "points_selector": points_selector,
            "wait": wait,
        }
        return SimpleNamespace()

    async def close(self) -> None:
        self.closed = True


class OverflowingNumber:
    def __float__(self) -> float:
        raise OverflowError


def valid_vector_config(dimensions: int = 768) -> models.VectorParams:
    return models.VectorParams(size=dimensions, distance=models.Distance.COSINE)


def test_missing_collection_is_created_with_cosine_vector_configuration() -> None:
    client = FakeQdrantClient()
    store = QdrantStore(
        client,
        collection_name="support_knowledge_base",
        vector_dimensions=768,
    )

    asyncio.run(store.ensure_collection())

    assert client.created_config is not None
    assert client.created_config.size == 768
    assert client.created_config.distance == models.Distance.COSINE
    assert client.get_collection_calls == 1
    assert client.vector_config is client.created_config


def test_created_collection_is_rejected_if_configuration_is_incompatible(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = FakeQdrantClient()
    get_collection = client.get_collection

    async def get_incompatible_collection(collection_name: str) -> object:
        collection = await get_collection(collection_name)
        return SimpleNamespace(
            config=SimpleNamespace(
                params=SimpleNamespace(vectors=valid_vector_config(3072))
            )
        )

    monkeypatch.setattr(client, "get_collection", get_incompatible_collection)
    store = QdrantStore(
        client,
        collection_name="support_knowledge_base",
        vector_dimensions=768,
    )

    with pytest.raises(QdrantCollectionConfigurationError):
        asyncio.run(store.ensure_collection())

    assert client.created_config is not None
    assert client.get_collection_calls == 1


def test_existing_collection_is_validated_without_recreation() -> None:
    client = FakeQdrantClient(exists=True, vector_config=valid_vector_config())
    store = QdrantStore(
        client,
        collection_name="support_knowledge_base",
        vector_dimensions=768,
    )

    asyncio.run(store.ensure_collection())

    assert client.created_config is None


@pytest.mark.parametrize(
    "vector_config",
    [
        valid_vector_config(dimensions=3072),
        models.VectorParams(size=768, distance=models.Distance.DOT),
        {"named": valid_vector_config()},
    ],
)
def test_incompatible_existing_collection_is_not_recreated(
    vector_config: object,
) -> None:
    client = FakeQdrantClient(exists=True, vector_config=vector_config)
    store = QdrantStore(
        client,
        collection_name="support_knowledge_base",
        vector_dimensions=768,
    )

    with pytest.raises(QdrantCollectionConfigurationError):
        asyncio.run(store.ensure_collection())

    assert client.created_config is None


def test_upsert_similarity_search_and_version_deletion() -> None:
    client = FakeQdrantClient(exists=True, vector_config=valid_vector_config())
    store = QdrantStore(
        client,
        collection_name="support_knowledge_base",
        vector_dimensions=768,
    )
    asyncio.run(store.ensure_collection())
    points = [
        models.PointStruct(
            id=index,
            vector=[0.0] * 768,
            payload={"document_id": 11, "version": 2},
        )
        for index in range(3)
    ]

    async def exercise_store() -> None:
        await store.upsert_points(points, batch_size=2)
        await store.search_similar([0.0] * 768, limit=5)
        await store.delete_document_version(document_id=11, version=2)

    asyncio.run(exercise_store())

    assert [len(batch) for batch in client.upsert_batches] == [2, 1]
    assert client.query is not None
    assert client.query["limit"] == 5
    assert client.query["with_payload"] is True
    assert client.delete_request is not None
    delete_filter = client.delete_request["points_selector"].filter
    assert [condition.key for condition in delete_filter.must] == [
        "document_id",
        "version",
    ]


def test_similarity_search_logs_safe_error_details(caplog: pytest.LogCaptureFixture) -> None:
    client = FakeQdrantClient(exists=True, vector_config=valid_vector_config())
    store = QdrantStore(
        client,
        collection_name="support_knowledge_base",
        vector_dimensions=768,
    )
    request = httpx.Request(
        "POST",
        "https://user:credential@qdrant.example.test/search?api_key=private",
    )
    response = httpx.Response(
        403,
        request=request,
        content=b"response-body-secret",
    )
    client.query_error = httpx.HTTPStatusError(
        "exception-message-secret",
        request=request,
        response=response,
    )

    async def search() -> None:
        await store.ensure_collection()
        await store.search_similar([0.0] * 768, limit=5)

    with caplog.at_level(
        logging.ERROR,
        logger="app.services.knowledge_base.qdrant_store",
    ):
        with pytest.raises(
            QdrantStoreError,
            match="Qdrant similarity search failed",
        ):
            asyncio.run(search())

    assert "Qdrant similarity search failed." in caplog.text
    assert "exception_class=HTTPStatusError" in caplog.text
    assert "http_status_code=403" in caplog.text
    for sensitive_value in (
        "credential",
        "api_key",
        "private",
        "exception-message-secret",
        "response-body-secret",
        "qdrant.example.test",
    ):
        assert sensitive_value not in caplog.text


def test_unexpected_response_logs_sanitized_validation_detail(
    caplog: pytest.LogCaptureFixture,
) -> None:
    client = FakeQdrantClient(exists=True, vector_config=valid_vector_config())
    store = QdrantStore(
        client,
        collection_name="support_knowledge_base",
        vector_dimensions=768,
    )
    body = (
        b'{"status":{"error":"Wrong input: vector dimension mismatch '
        b'(expected 768, got 3); api_key=sk-secret-value-long; '
        b'Authorization: Bearer bearer-secret; '
        b'endpoint=https://user:password@qdrant.example.test/search?api_key=url-secret"}}'
    )
    client.query_error = UnexpectedResponse(
        400,
        "Bad Request",
        body,
        httpx.Headers(),
    )

    async def search() -> None:
        await store.ensure_collection()
        await store.search_similar([0.0] * 768, limit=5)

    with caplog.at_level(
        logging.ERROR,
        logger="app.services.knowledge_base.qdrant_store",
    ):
        with pytest.raises(QdrantStoreError, match="similarity search failed"):
            asyncio.run(search())

    assert "http_status_code=400" in caplog.text
    assert (
        "qdrant_error_detail=Wrong input: vector dimension mismatch "
        "(expected 768, got 3)"
    ) in caplog.text
    assert "api_key=[REDACTED]" in caplog.text
    assert "Authorization: [REDACTED]" in caplog.text
    assert "[REDACTED_URL]" in caplog.text
    for sensitive_value in (
        "sk-secret-value-long",
        "bearer-secret",
        "user:password",
        "qdrant.example.test",
        "url-secret",
    ):
        assert sensitive_value not in caplog.text


def test_verify_points_confirms_all_upserted_ids() -> None:
    client = FakeQdrantClient(exists=True, vector_config=valid_vector_config())
    store = QdrantStore(
        client,
        collection_name="support_knowledge_base",
        vector_dimensions=768,
    )
    point = models.PointStruct(id="point-one", vector=[0.0] * 768, payload={})

    async def verify() -> None:
        await store.ensure_collection()
        await store.upsert_points([point])
        await store.verify_points(["point-one"])

    asyncio.run(verify())
    assert "point-one" in client.stored_points


def test_verify_points_rejects_missing_ids() -> None:
    client = FakeQdrantClient(exists=True, vector_config=valid_vector_config())
    store = QdrantStore(
        client,
        collection_name="support_knowledge_base",
        vector_dimensions=768,
    )

    async def verify() -> None:
        await store.ensure_collection()
        await store.verify_points(["missing"])

    with pytest.raises(QdrantStoreError, match="did not confirm"):
        asyncio.run(verify())


def test_store_requires_validated_collection_and_valid_query_dimensions() -> None:
    client = FakeQdrantClient()
    store = QdrantStore(
        client,
        collection_name="support_knowledge_base",
        vector_dimensions=768,
    )

    with pytest.raises(QdrantStoreError, match="validated"):
        asyncio.run(store.search_similar([0.0] * 768, limit=5))

    asyncio.run(store.ensure_collection())
    with pytest.raises(ValueError, match="exactly 768"):
        asyncio.run(store.search_similar([0.0] * 3, limit=5))


def test_unready_search_logs_fixed_readiness_diagnostic(
    caplog: pytest.LogCaptureFixture,
) -> None:
    client = FakeQdrantClient()
    store = QdrantStore(
        client,
        collection_name="support_knowledge_base",
        vector_dimensions=768,
    )

    with caplog.at_level(
        logging.ERROR,
        logger="app.services.knowledge_base.qdrant_store",
    ):
        with pytest.raises(
            QdrantStoreError,
            match="The Qdrant collection must be validated before use.",
        ):
            asyncio.run(store.search_similar([0.0] * 768, limit=5))

    assert caplog.messages == [
        "Qdrant store readiness check failed. collection_ready=False"
    ]


def test_ready_search_does_not_log_readiness_failure(
    caplog: pytest.LogCaptureFixture,
) -> None:
    client = FakeQdrantClient(exists=True, vector_config=valid_vector_config())
    store = QdrantStore(
        client,
        collection_name="support_knowledge_base",
        vector_dimensions=768,
    )

    async def search() -> None:
        await store.ensure_collection()
        await store.search_similar([0.0] * 768, limit=5)

    with caplog.at_level(
        logging.INFO,
        logger="app.services.knowledge_base.qdrant_store",
    ):
        asyncio.run(search())

    assert not any(
        "Qdrant store readiness check failed." in message
        for message in caplog.messages
    )
    assert any(
        "operation=qdrant_similarity_search event=started" in message
        for message in caplog.messages
    )
    assert any(
        "operation=qdrant_similarity_search event=completed result_count=0"
        in message
        for message in caplog.messages
    )
    assert not [
        record
        for record in caplog.records
        if record.levelno >= logging.ERROR
    ]


@pytest.mark.parametrize(
    "invalid_value",
    ["not-a-number", object(), OverflowingNumber()],
)
def test_upsert_rejects_non_numeric_point_vectors(invalid_value: object) -> None:
    client = FakeQdrantClient(exists=True, vector_config=valid_vector_config())
    store = QdrantStore(
        client,
        collection_name="support_knowledge_base",
        vector_dimensions=768,
    )
    asyncio.run(store.ensure_collection())
    point = SimpleNamespace(vector=[invalid_value] + [0.0] * 767)

    with pytest.raises(ValueError, match="numeric"):
        asyncio.run(store.upsert_points([point]))


def test_upsert_rejects_incorrect_vector_dimensions() -> None:
    client = FakeQdrantClient(exists=True, vector_config=valid_vector_config())
    store = QdrantStore(
        client,
        collection_name="support_knowledge_base",
        vector_dimensions=768,
    )
    asyncio.run(store.ensure_collection())
    point = SimpleNamespace(vector=[0.0] * 3)

    with pytest.raises(ValueError, match="exactly 768"):
        asyncio.run(store.upsert_points([point]))


def test_upsert_rejects_non_finite_point_vectors() -> None:
    client = FakeQdrantClient(exists=True, vector_config=valid_vector_config())
    store = QdrantStore(
        client,
        collection_name="support_knowledge_base",
        vector_dimensions=768,
    )
    asyncio.run(store.ensure_collection())
    point = SimpleNamespace(vector=[float("nan")] * 768)

    with pytest.raises(ValueError, match="finite"):
        asyncio.run(store.upsert_points([point]))


@pytest.mark.parametrize(
    "invalid_value",
    ["not-a-number", object(), OverflowingNumber()],
)
def test_search_rejects_non_numeric_query_vectors(invalid_value: object) -> None:
    client = FakeQdrantClient(exists=True, vector_config=valid_vector_config())
    store = QdrantStore(
        client,
        collection_name="support_knowledge_base",
        vector_dimensions=768,
    )
    asyncio.run(store.ensure_collection())

    with pytest.raises(ValueError, match="numeric"):
        asyncio.run(
            store.search_similar(
                [invalid_value] + [0.0] * 767,
                limit=5,
            )
        )


def test_search_rejects_non_finite_query_vectors() -> None:
    client = FakeQdrantClient(exists=True, vector_config=valid_vector_config())
    store = QdrantStore(
        client,
        collection_name="support_knowledge_base",
        vector_dimensions=768,
    )
    asyncio.run(store.ensure_collection())

    with pytest.raises(ValueError, match="finite"):
        asyncio.run(
            store.search_similar(
                [float("inf")] + [0.0] * 767,
                limit=5,
            )
        )


def test_search_rejects_incorrect_query_dimensions() -> None:
    client = FakeQdrantClient(exists=True, vector_config=valid_vector_config())
    store = QdrantStore(
        client,
        collection_name="support_knowledge_base",
        vector_dimensions=768,
    )
    asyncio.run(store.ensure_collection())

    with pytest.raises(ValueError, match="exactly 768"):
        asyncio.run(store.search_similar([0.0] * 3, limit=5))


def test_qdrant_client_errors_are_sanitized() -> None:
    client = FakeQdrantClient(vector_config=httpx.ConnectError("private endpoint"))
    store = QdrantStore(
        client,
        collection_name="support_knowledge_base",
        vector_dimensions=768,
    )

    with pytest.raises(QdrantStoreError) as error:
        asyncio.run(store.ensure_collection())

    assert "private endpoint" not in str(error.value)


def test_qdrant_dependency_closes_async_client(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    client = FakeQdrantClient()
    constructor_args: dict[str, object] = {}

    def create_client(**kwargs: object) -> FakeQdrantClient:
        constructor_args.update(kwargs)
        return client

    monkeypatch.setattr(qdrant_dependency, "AsyncQdrantClient", create_client)
    monkeypatch.setattr(
        qdrant_dependency,
        "settings",
        SimpleNamespace(
            qdrant_url="https://qdrant.example.test",
            qdrant_api_key=SecretStr("qdrant-test-key"),
            qdrant_collection_name="support_knowledge_base",
            gemini_embedding_dimensions=768,
        ),
    )

    async def consume_dependency() -> QdrantStore:
        dependency = qdrant_dependency.get_qdrant_store()
        store = await anext(dependency)
        await dependency.aclose()
        return store

    with caplog.at_level(
        logging.INFO,
        logger="app.dependencies.qdrant",
    ):
        store = asyncio.run(consume_dependency())

    assert isinstance(store, QdrantStore)
    assert constructor_args == {
        "url": "https://qdrant.example.test",
        "api_key": "qdrant-test-key",
    }
    assert client.created_config is not None
    assert client.closed
    assert "operation=qdrant_client_creation event=completed" in caplog.text
    assert "operation=qdrant_collection_validation event=completed" in caplog.text
    assert "operation=qdrant_dependency_cleanup event=completed" in caplog.text
    assert not [
        record
        for record in caplog.records
        if record.levelno >= logging.ERROR
    ]


def test_qdrant_collection_initialization_failure_is_logged_safely(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    client = FakeQdrantClient(
        vector_config=httpx.ConnectError("private endpoint and credential")
    )

    def create_client(**_kwargs: object) -> FakeQdrantClient:
        return client

    monkeypatch.setattr(qdrant_dependency, "AsyncQdrantClient", create_client)
    monkeypatch.setattr(
        qdrant_dependency,
        "settings",
        SimpleNamespace(
            qdrant_url="https://qdrant.example.test",
            qdrant_api_key=SecretStr("private-api-key"),
            qdrant_collection_name="support_knowledge_base",
            gemini_embedding_dimensions=768,
        ),
    )

    async def get_store() -> None:
        await anext(qdrant_dependency.get_qdrant_store())

    with caplog.at_level(logging.ERROR):
        with pytest.raises(QdrantStoreError):
            asyncio.run(get_store())

    assert "operation=qdrant_collection_validation event=failed" in caplog.text
    assert "exception_class=ConnectError" in caplog.text
    for sensitive_value in (
        "private endpoint",
        "credential",
        "private-api-key",
        "qdrant.example.test",
    ):
        assert sensitive_value not in caplog.text
    assert client.closed


def test_qdrant_dependency_requires_connection_settings(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        qdrant_dependency,
        "settings",
        SimpleNamespace(
            qdrant_url=None,
            qdrant_api_key=None,
        ),
    )

    async def get_store() -> None:
        await anext(qdrant_dependency.get_qdrant_store())

    with pytest.raises(QdrantConfigurationError):
        asyncio.run(get_store())
