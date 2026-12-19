import asyncio
import logging
from collections.abc import Sequence
from types import SimpleNamespace

import httpx
import pytest
from google.genai import errors, types

from app.services.knowledge_base.embeddings import (
    EmbeddingInputError,
    EmbeddingProviderError,
    EmbeddingResponseError,
    EmbeddingTimeoutError,
    GeminiEmbeddingService,
)


class FakeEmbeddingModels:
    def __init__(
        self,
        vectors: Sequence[Sequence[float]] | None = None,
        *,
        error: Exception | None = None,
        delay_seconds: float = 0,
    ) -> None:
        self.vectors = vectors
        self.error = error
        self.delay_seconds = delay_seconds
        self.requests: list[dict[str, object]] = []
        self.token_requests: list[dict[str, object]] = []
        self._next_vector = 0

    async def count_tokens(
        self,
        *,
        model: str,
        contents: str,
    ) -> types.CountTokensResponse:
        self.token_requests.append({"model": model, "contents": contents})
        if self.delay_seconds:
            await asyncio.sleep(self.delay_seconds)
        if self.error is not None:
            raise self.error
        return types.CountTokensResponse(total_tokens=len(contents.split()))

    async def embed_content(
        self,
        *,
        model: str,
        contents: list[str],
        config: types.EmbedContentConfig,
    ) -> types.EmbedContentResponse:
        self.requests.append(
            {"model": model, "contents": contents, "config": config}
        )
        if self.delay_seconds:
            await asyncio.sleep(self.delay_seconds)
        if self.error is not None:
            raise self.error
        if self.vectors is None:
            raise AssertionError("Fake embedding vectors must be configured.")
        batch_vectors = self.vectors[
            self._next_vector : self._next_vector + len(contents)
        ]
        self._next_vector += len(contents)
        return types.EmbedContentResponse(
            embeddings=[
                types.ContentEmbedding(values=list(vector))
                for vector in batch_vectors
            ]
        )


class FakeGeminiClient:
    def __init__(self, models: FakeEmbeddingModels) -> None:
        self.aio = SimpleNamespace(models=models)


def make_service(
    models: FakeEmbeddingModels,
    *,
    dimensions: int = 3,
    timeout_seconds: float = 1.0,
) -> GeminiEmbeddingService:
    return GeminiEmbeddingService(
        client=FakeGeminiClient(models),
        model="gemini-embedding-test",
        dimensions=dimensions,
        timeout_seconds=timeout_seconds,
    )


def test_document_embeddings_use_task_type_and_normalize_batches() -> None:
    models = FakeEmbeddingModels([[3, 0, 4], [0, 2, 0], [1, 2, 2]])
    service = make_service(models)

    vectors = asyncio.run(
        service.embed_documents(
            ["First document", "Second document", "Third document"],
            batch_size=2,
        )
    )

    assert len(models.requests) == 2
    assert [len(request["contents"]) for request in models.requests] == [2, 1]
    assert all(
        request["model"] == "gemini-embedding-test"
        and request["config"].task_type == "RETRIEVAL_DOCUMENT"
        and request["config"].output_dimensionality == 3
        for request in models.requests
    )
    assert vectors[0] == pytest.approx([0.6, 0.0, 0.8])
    assert vectors[1] == pytest.approx([0.0, 1.0, 0.0])
    assert vectors[2] == pytest.approx([1 / 3, 2 / 3, 2 / 3])


def test_query_embedding_uses_query_task_type_and_logs_dimensions_safely(
    caplog: pytest.LogCaptureFixture,
) -> None:
    models = FakeEmbeddingModels([[3, 4, 0]])
    service = make_service(models)

    with caplog.at_level(
        logging.INFO,
        logger="app.services.knowledge_base.embeddings",
    ):
        vector = asyncio.run(service.embed_query("private query contents"))

    assert vector == pytest.approx([0.6, 0.8, 0.0])
    assert models.requests[0]["config"].task_type == "RETRIEVAL_QUERY"
    assert "operation=gemini_query_embedding event=started" in caplog.text
    assert (
        "operation=gemini_query_embedding event=completed vector_dimensions=3"
        in caplog.text
    )
    assert "private query contents" not in caplog.text


def test_count_tokens_uses_the_configured_gemini_model() -> None:
    models = FakeEmbeddingModels()
    service = make_service(models)

    token_count = asyncio.run(service.count_tokens("How to return a product?"))

    assert token_count == 5
    assert models.token_requests == [
        {
            "model": "gemini-embedding-test",
            "contents": "How to return a product?",
        }
    ]


def test_count_tokens_maps_provider_failures_without_exposing_details() -> None:
    service = make_service(
        FakeEmbeddingModels(
            error=errors.APIError(503, {"error": {"message": "secret-value"}})
        )
    )

    with pytest.raises(EmbeddingProviderError) as error:
        asyncio.run(service.count_tokens("Document text"))

    assert "secret-value" not in str(error.value)


def test_count_tokens_rejects_empty_input_and_handles_timeouts() -> None:
    service = make_service(FakeEmbeddingModels())
    with pytest.raises(EmbeddingInputError):
        asyncio.run(service.count_tokens("  "))

    service = make_service(
        FakeEmbeddingModels(delay_seconds=0.1),
        timeout_seconds=0.001,
    )
    with pytest.raises(EmbeddingTimeoutError):
        asyncio.run(service.count_tokens("Document text"))


def test_empty_embedding_inputs_are_handled_without_api_calls() -> None:
    models = FakeEmbeddingModels([])
    service = make_service(models)

    assert asyncio.run(service.embed_documents([])) == []
    with pytest.raises(EmbeddingInputError):
        asyncio.run(service.embed_documents(["  "]))
    with pytest.raises(EmbeddingInputError):
        asyncio.run(service.embed_query(""))
    assert models.requests == []


def test_embedding_response_dimension_is_validated() -> None:
    service = make_service(FakeEmbeddingModels([[1, 2]]))

    with pytest.raises(EmbeddingResponseError, match="dimension"):
        asyncio.run(service.embed_query("Search query"))


def test_embedding_response_rejects_zero_or_non_finite_vectors() -> None:
    service = make_service(FakeEmbeddingModels([[0, 0, 0]]))

    with pytest.raises(EmbeddingResponseError, match="empty"):
        asyncio.run(service.embed_query("Search query"))

    service = make_service(FakeEmbeddingModels([[float("nan"), 0, 1]]))
    with pytest.raises(EmbeddingResponseError, match="invalid"):
        asyncio.run(service.embed_query("Search query"))


def test_embedding_provider_errors_are_sanitized(
    caplog: pytest.LogCaptureFixture,
) -> None:
    models = FakeEmbeddingModels(
        error=errors.APIError(503, {"error": {"message": "secret-value"}})
    )
    service = make_service(models)

    with caplog.at_level(
        logging.ERROR,
        logger="app.services.knowledge_base.embeddings",
    ):
        with pytest.raises(EmbeddingProviderError) as error:
            asyncio.run(service.embed_query("private query contents"))

    assert "secret-value" not in str(error.value)
    assert "operation=gemini_query_embedding event=failed" in caplog.text
    assert "exception_class=EmbeddingProviderError" in caplog.text
    assert "secret-value" not in caplog.text
    assert "private query contents" not in caplog.text


def test_embedding_timeouts_are_reported_safely() -> None:
    models = FakeEmbeddingModels(
        [[1, 0, 0]],
        delay_seconds=0.1,
    )
    service = make_service(models, timeout_seconds=0.001)

    with pytest.raises(EmbeddingTimeoutError):
        asyncio.run(service.embed_query("Search query"))


def test_http_timeouts_map_to_embedding_timeout() -> None:
    service = make_service(
        FakeEmbeddingModels(error=httpx.ReadTimeout("private timeout"))
    )

    with pytest.raises(EmbeddingTimeoutError):
        asyncio.run(service.embed_query("Search query"))
