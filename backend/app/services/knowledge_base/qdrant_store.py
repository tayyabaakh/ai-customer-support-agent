import json
import logging
import math
import re
from collections.abc import Sequence
from uuid import UUID

import httpx
from qdrant_client import AsyncQdrantClient, models
from qdrant_client.http.exceptions import (
    ApiException,
    ResponseHandlingException,
    UnexpectedResponse,
)

logger = logging.getLogger(__name__)

_MAX_QDRANT_ERROR_BODY_BYTES = 16_384
_MAX_QDRANT_ERROR_DETAIL_LENGTH = 512
_URL_PATTERN = re.compile(r"(?i)\b(?:https?|grpc)://[^\s<>\"']+")
_SENSITIVE_FIELD_PATTERN = re.compile(
    r"""(?ix)
    (?P<prefix>["']?
        (?:api[\s_-]?key|authorization|access[_-]?token|refresh[_-]?token|
           token|password|passwd|secret|credential|private[_-]?key|
           client[_-]?secret|cookie|set-cookie)
    ["']?\s*[:=]\s*)
    (?:
        "[^"]*" |
        '[^']*' |
        (?:bearer\s+)?[^\s,;}\]]+
    )
    """
)
_BEARER_TOKEN_PATTERN = re.compile(
    r"(?i)\bbearer\s+[A-Za-z0-9._~+/-]+=*"
)
_COMMON_SECRET_PATTERN = re.compile(
    r"\b(?:AIza[0-9A-Za-z_-]{20,}|(?:sk|pk)-[A-Za-z0-9_-]{16,}|"
    r"gh[pousr]_[A-Za-z0-9_]{20,}|eyJ[A-Za-z0-9_-]{10,}\."
    r"[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,})\b"
)


_QDRANT_CLIENT_ERRORS = (
    ApiException,
    ResponseHandlingException,
    UnexpectedResponse,
    httpx.HTTPError,
)


class QdrantStoreError(RuntimeError):
    """Base exception for vector store operation failures."""


class QdrantConfigurationError(QdrantStoreError):
    """Raised when Qdrant connection configuration is incomplete."""


class QdrantCollectionConfigurationError(QdrantStoreError):
    """Raised when an existing collection does not match the configured vectors."""


def _safe_http_status_code(error: Exception) -> int | None:
    status_code = getattr(error, "status_code", None)
    if not isinstance(status_code, int) or isinstance(status_code, bool):
        response = getattr(error, "response", None)
        status_code = getattr(response, "status_code", None)
    if (
        isinstance(status_code, int)
        and not isinstance(status_code, bool)
        and 100 <= status_code <= 599
    ):
        return status_code
    return None


def _safe_qdrant_error_detail(error: Exception) -> str | None:
    if not isinstance(error, UnexpectedResponse):
        return None

    content = error.content
    if not isinstance(content, bytes) or len(content) > _MAX_QDRANT_ERROR_BODY_BYTES:
        return None
    try:
        body = json.loads(content)
    except (UnicodeDecodeError, json.JSONDecodeError, RecursionError):
        return None

    status = body.get("status") if isinstance(body, dict) else None
    detail = status.get("error") if isinstance(status, dict) else None
    if not isinstance(detail, str) or not detail.strip():
        return None

    safe_detail = _URL_PATTERN.sub("[REDACTED_URL]", detail)
    safe_detail = _SENSITIVE_FIELD_PATTERN.sub(
        lambda match: f"{match.group('prefix')}[REDACTED]",
        safe_detail,
    )
    safe_detail = _BEARER_TOKEN_PATTERN.sub("Bearer [REDACTED]", safe_detail)
    safe_detail = _COMMON_SECRET_PATTERN.sub("[REDACTED]", safe_detail)
    safe_detail = " ".join(safe_detail.split())
    return safe_detail[:_MAX_QDRANT_ERROR_DETAIL_LENGTH]


class QdrantStore:
    def __init__(
        self,
        client: AsyncQdrantClient,
        *,
        collection_name: str,
        vector_dimensions: int,
    ) -> None:
        if not collection_name:
            raise ValueError("collection_name must not be empty.")
        if vector_dimensions <= 0:
            raise ValueError("vector_dimensions must be greater than zero.")

        self._client = client
        self._collection_name = collection_name
        self._vector_dimensions = vector_dimensions
        self._collection_ready = False

    async def ensure_collection(self) -> None:
        try:
            if not await self._client.collection_exists(self._collection_name):
                await self._client.create_collection(
                    collection_name=self._collection_name,
                    vectors_config=models.VectorParams(
                        size=self._vector_dimensions,
                        distance=models.Distance.COSINE,
                    ),
                )
            await self._validate_existing_collection()
        except _QDRANT_CLIENT_ERRORS as error:
            logger.error(
                "operation=qdrant_collection_validation event=failed "
                "exception_class=%s http_status_code=%s",
                type(error).__name__,
                _safe_http_status_code(error),
                extra={
                    "operation": "qdrant_collection_validation",
                    "event": "failed",
                    "exception_class": type(error).__name__,
                    "http_status_code": _safe_http_status_code(error),
                },
            )
            raise QdrantStoreError("Qdrant collection setup failed.") from None
        self._collection_ready = True

    async def _validate_existing_collection(self) -> None:
        collection = await self._client.get_collection(self._collection_name)
        vector_config = collection.config.params.vectors
        if not isinstance(vector_config, models.VectorParams):
            raise QdrantCollectionConfigurationError(
                "The Qdrant collection must use one unnamed dense vector."
            )
        if (
            vector_config.size != self._vector_dimensions
            or vector_config.distance != models.Distance.COSINE
        ):
            raise QdrantCollectionConfigurationError(
                "The Qdrant collection vector size or distance metric is incompatible."
            )

    def _ensure_ready(self) -> None:
        if not self._collection_ready:
            logger.error(
                "Qdrant store readiness check failed. collection_ready=%s",
                self._collection_ready,
                extra={
                    "operation": "qdrant_store_readiness",
                    "event": "failed",
                    "collection_ready": self._collection_ready,
                },
            )
            raise QdrantStoreError(
                "The Qdrant collection must be validated before use."
            )

    def _validate_vector(self, vector: object, *, field_name: str) -> None:
        if isinstance(vector, (str, bytes)) or not isinstance(vector, Sequence):
            raise ValueError(f"{field_name} must be a numeric sequence.")

        try:
            vector_length = len(vector)
        except (OverflowError, TypeError, ValueError):
            raise ValueError(f"{field_name} must be a numeric sequence.") from None
        if vector_length != self._vector_dimensions:
            raise ValueError(
                f"{field_name} must contain exactly "
                f"{self._vector_dimensions} values."
            )

        try:
            numeric_values = []
            for value in vector:
                if isinstance(value, (bool, str, bytes)):
                    raise ValueError
                numeric_values.append(float(value))
        except (OverflowError, TypeError, ValueError):
            raise ValueError(f"{field_name} values must be numeric.") from None

        if any(not math.isfinite(value) for value in numeric_values):
            raise ValueError(f"{field_name} values must be finite.")

    async def upsert_points(
        self,
        points: Sequence[models.PointStruct],
        *,
        batch_size: int = 64,
    ) -> None:
        self._ensure_ready()
        if batch_size <= 0:
            raise ValueError("batch_size must be greater than zero.")
        for point in points:
            self._validate_vector(point.vector, field_name="point vector")

        for start in range(0, len(points), batch_size):
            try:
                await self._client.upsert(
                    collection_name=self._collection_name,
                    points=list(points[start : start + batch_size]),
                    wait=True,
                )
            except _QDRANT_CLIENT_ERRORS:
                raise QdrantStoreError("Qdrant point upsert failed.") from None

    async def verify_points(self, point_ids: Sequence[str | int | UUID]) -> None:
        self._ensure_ready()
        if not point_ids:
            raise ValueError("point_ids must not be empty.")

        try:
            records = await self._client.retrieve(
                collection_name=self._collection_name,
                ids=list(point_ids),
                with_payload=False,
                with_vectors=False,
            )
        except _QDRANT_CLIENT_ERRORS:
            raise QdrantStoreError("Qdrant point verification failed.") from None

        expected_ids = {str(point_id) for point_id in point_ids}
        retrieved_ids = {str(record.id) for record in records}
        if retrieved_ids != expected_ids:
            raise QdrantStoreError(
                "Qdrant did not confirm all requested points."
            )

    async def search_similar(
        self,
        query_vector: Sequence[float],
        *,
        limit: int,
        query_filter: models.Filter | None = None,
    ) -> list[models.ScoredPoint]:
        logger.info(
            "operation=qdrant_similarity_search event=started",
            extra={
                "operation": "qdrant_similarity_search",
                "event": "started",
            },
        )
        self._ensure_ready()
        self._validate_vector(query_vector, field_name="query_vector")
        if limit <= 0:
            raise ValueError("limit must be greater than zero.")

        try:
            response = await self._client.query_points(
                collection_name=self._collection_name,
                query=list(query_vector),
                query_filter=query_filter,
                limit=limit,
                with_payload=True,
            )
        except _QDRANT_CLIENT_ERRORS as error:
            error_detail = _safe_qdrant_error_detail(error)
            logger.error(
                "Qdrant similarity search failed. exception_class=%s "
                "http_status_code=%s qdrant_error_detail=%s",
                type(error).__name__,
                _safe_http_status_code(error),
                error_detail or "unavailable",
                extra={
                    "operation": "qdrant_similarity_search",
                    "event": "failed",
                    "exception_class": type(error).__name__,
                    "http_status_code": _safe_http_status_code(error),
                    "qdrant_error_detail": error_detail,
                },
            )
            raise QdrantStoreError("Qdrant similarity search failed.") from None
        logger.info(
            "operation=qdrant_similarity_search event=completed result_count=%d",
            len(response.points),
            extra={
                "operation": "qdrant_similarity_search",
                "event": "completed",
                "result_count": len(response.points),
            },
        )
        return response.points

    async def delete_document_version(
        self,
        document_id: int,
        version: int,
    ) -> None:
        self._ensure_ready()
        if document_id <= 0 or version <= 0:
            raise ValueError("document_id and version must be greater than zero.")

        document_filter = models.Filter(
            must=[
                models.FieldCondition(
                    key="document_id",
                    match=models.MatchValue(value=document_id),
                ),
                models.FieldCondition(
                    key="version",
                    match=models.MatchValue(value=version),
                ),
            ]
        )
        try:
            await self._client.delete(
                collection_name=self._collection_name,
                points_selector=models.FilterSelector(filter=document_filter),
                wait=True,
            )
        except _QDRANT_CLIENT_ERRORS:
            raise QdrantStoreError("Qdrant point deletion failed.") from None
