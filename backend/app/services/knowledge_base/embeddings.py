import asyncio
import logging
import math
from collections.abc import Sequence
from typing import Literal, Protocol

import httpx
from google import genai
from google.genai import errors, types

from app.core.config import settings

EmbeddingTask = Literal["RETRIEVAL_DOCUMENT", "RETRIEVAL_QUERY"]
DEFAULT_EMBEDDING_BATCH_SIZE = 32
logger = logging.getLogger(__name__)


class EmbeddingError(Exception):
    """Base exception for Gemini embedding failures."""


class EmbeddingConfigurationError(EmbeddingError):
    """Raised when embedding configuration is incomplete or invalid."""


class EmbeddingInputError(EmbeddingError):
    """Raised when embedding input is empty or invalid."""


class EmbeddingTimeoutError(EmbeddingError):
    """Raised when Gemini embedding exceeds its configured timeout."""


class EmbeddingProviderError(EmbeddingError):
    """Raised when the Gemini embedding API request fails."""


class EmbeddingResponseError(EmbeddingError):
    """Raised when Gemini returns unusable embedding vectors."""


class AsyncEmbeddingModels(Protocol):
    async def count_tokens(
        self,
        *,
        model: str,
        contents: str,
    ) -> types.CountTokensResponse: ...

    async def embed_content(
        self,
        *,
        model: str,
        contents: list[str],
        config: types.EmbedContentConfig,
    ) -> types.EmbedContentResponse: ...


class AsyncEmbeddingClient(Protocol):
    models: AsyncEmbeddingModels

    async def aclose(self) -> None: ...


class GeminiClient(Protocol):
    aio: AsyncEmbeddingClient


class GeminiEmbeddingService:
    def __init__(
        self,
        client: GeminiClient | None = None,
        *,
        model: str | None = None,
        dimensions: int | None = None,
        timeout_seconds: float | None = None,
    ) -> None:
        selected_dimensions = (
            settings.gemini_embedding_dimensions
            if dimensions is None
            else dimensions
        )
        selected_timeout = (
            settings.gemini_timeout_seconds
            if timeout_seconds is None
            else timeout_seconds
        )
        if selected_dimensions <= 0:
            raise EmbeddingConfigurationError(
                "Embedding dimensions must be greater than zero."
            )
        if not math.isfinite(selected_timeout) or selected_timeout <= 0:
            raise EmbeddingConfigurationError(
                "Embedding timeout must be greater than zero."
            )

        self._model = model or settings.gemini_embedding_model
        self._dimensions = selected_dimensions
        self._timeout_seconds = selected_timeout
        self._owns_client = client is None

        if client is None:
            api_key = settings.gemini_api_key.get_secret_value()
            if not api_key:
                raise EmbeddingConfigurationError(
                    "Gemini API key is not configured."
                )
            client = genai.Client(
                api_key=api_key,
                http_options=types.HttpOptions(
                    timeout=int(selected_timeout * 1000),
                ),
            )

        self._client = client

    async def embed_documents(
        self,
        texts: Sequence[str],
        *,
        batch_size: int = DEFAULT_EMBEDDING_BATCH_SIZE,
    ) -> list[list[float]]:
        return await self._embed_texts(
            texts,
            task_type="RETRIEVAL_DOCUMENT",
            batch_size=batch_size,
        )

    async def embed_query(self, query: str) -> list[float]:
        logger.info(
            "operation=gemini_query_embedding event=started",
            extra={
                "operation": "gemini_query_embedding",
                "event": "started",
            },
        )
        try:
            vectors = await self._embed_texts(
                [query],
                task_type="RETRIEVAL_QUERY",
                batch_size=1,
            )
        except Exception as error:
            logger.error(
                "operation=gemini_query_embedding event=failed "
                "exception_class=%s",
                type(error).__name__,
                extra={
                    "operation": "gemini_query_embedding",
                    "event": "failed",
                    "exception_class": type(error).__name__,
                },
            )
            raise
        vector = vectors[0]
        logger.info(
            "operation=gemini_query_embedding event=completed "
            "vector_dimensions=%d",
            len(vector),
            extra={
                "operation": "gemini_query_embedding",
                "event": "completed",
                "vector_dimensions": len(vector),
            },
        )
        return vector

    async def count_tokens(self, text: str) -> int:
        if not isinstance(text, str) or not text.strip():
            raise EmbeddingInputError("Token-count input must not be empty.")

        try:
            response = await asyncio.wait_for(
                self._client.aio.models.count_tokens(
                    model=self._model,
                    contents=text,
                ),
                timeout=self._timeout_seconds,
            )
        except (TimeoutError, httpx.TimeoutException):
            raise EmbeddingTimeoutError(
                "Gemini token-count request timed out."
            ) from None
        except (errors.APIError, httpx.HTTPError):
            raise EmbeddingProviderError(
                "Gemini token-count request failed."
            ) from None

        total_tokens = getattr(response, "total_tokens", None)
        if (
            isinstance(total_tokens, bool)
            or not isinstance(total_tokens, int)
            or total_tokens < 0
        ):
            raise EmbeddingResponseError(
                "Gemini returned an invalid token count."
            )
        return total_tokens

    async def _embed_texts(
        self,
        texts: Sequence[str],
        *,
        task_type: EmbeddingTask,
        batch_size: int,
    ) -> list[list[float]]:
        if batch_size <= 0:
            raise ValueError("batch_size must be greater than zero.")
        if any(not isinstance(text, str) or not text.strip() for text in texts):
            raise EmbeddingInputError("Embedding inputs must not be empty.")
        if not texts:
            return []

        normalized_vectors: list[list[float]] = []
        for start in range(0, len(texts), batch_size):
            batch = list(texts[start : start + batch_size])
            response = await self._request_embeddings(batch, task_type)
            embeddings = getattr(response, "embeddings", None)
            if embeddings is None or len(embeddings) != len(batch):
                raise EmbeddingResponseError(
                    "Gemini returned an incomplete embedding response."
                )
            normalized_vectors.extend(
                self._normalize_embedding(getattr(embedding, "values", None))
                for embedding in embeddings
            )
        return normalized_vectors

    async def _request_embeddings(
        self,
        texts: list[str],
        task_type: EmbeddingTask,
    ) -> types.EmbedContentResponse:
        try:
            return await asyncio.wait_for(
                self._client.aio.models.embed_content(
                    model=self._model,
                    contents=texts,
                    config=types.EmbedContentConfig(
                        task_type=task_type,
                        output_dimensionality=self._dimensions,
                    ),
                ),
                timeout=self._timeout_seconds,
            )
        except (TimeoutError, httpx.TimeoutException):
            raise EmbeddingTimeoutError(
                "Gemini embedding request timed out."
            ) from None
        except (errors.APIError, httpx.HTTPError):
            raise EmbeddingProviderError(
                "Gemini embedding request failed."
            ) from None

    def _normalize_embedding(self, values: Sequence[float] | None) -> list[float]:
        if (
            values is None
            or isinstance(values, (str, bytes))
            or not isinstance(values, Sequence)
            or len(values) != self._dimensions
        ):
            raise EmbeddingResponseError(
                "Gemini returned an embedding with an unexpected dimension."
            )
        try:
            vector = [float(value) for value in values]
        except (OverflowError, TypeError, ValueError):
            raise EmbeddingResponseError(
                "Gemini returned an invalid embedding vector."
            ) from None

        if any(not math.isfinite(value) for value in vector):
            raise EmbeddingResponseError(
                "Gemini returned an invalid embedding vector."
            )

        norm = math.hypot(*vector)
        if norm == 0:
            raise EmbeddingResponseError(
                "Gemini returned an empty embedding vector."
            )
        return [value / norm for value in vector]

    async def aclose(self) -> None:
        if self._owns_client:
            await self._client.aio.aclose()
