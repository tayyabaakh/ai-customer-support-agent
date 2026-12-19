import logging
import math

from qdrant_client import models
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import KnowledgeDocument, KnowledgeDocumentStatus
from app.schemas.knowledge_search import (
    MAX_KNOWLEDGE_QUERY_LENGTH,
    MAX_KNOWLEDGE_SEARCH_RESULTS,
    KnowledgeSearchResponse,
    KnowledgeSearchResult,
)
from app.services.knowledge_base.embeddings import GeminiEmbeddingService
from app.services.knowledge_base.qdrant_store import QdrantStore

logger = logging.getLogger(__name__)


class RetrievalInputError(ValueError):
    """Raised when a query or result limit is invalid."""


class RetrievalResultError(RuntimeError):
    """Raised when Qdrant returns unusable result metadata."""


class KnowledgeBaseRetrievalService:
    def __init__(
        self,
        db: Session,
        embedding_service: GeminiEmbeddingService,
        qdrant_store: QdrantStore,
        *,
        default_limit: int,
    ) -> None:
        if not 1 <= default_limit <= MAX_KNOWLEDGE_SEARCH_RESULTS:
            raise ValueError(
                "default_limit must be within the supported result range."
            )
        self._db = db
        self._embedding_service = embedding_service
        self._qdrant_store = qdrant_store
        self._default_limit = default_limit

    async def search(
        self,
        query: str,
        *,
        limit: int | None = None,
    ) -> KnowledgeSearchResponse:
        if not isinstance(query, str) or not query.strip():
            raise RetrievalInputError("Query must not be empty.")
        normalized_query = query.strip()
        if len(normalized_query) > MAX_KNOWLEDGE_QUERY_LENGTH:
            raise RetrievalInputError("Query exceeds the maximum length.")
        result_limit = self._default_limit if limit is None else limit
        if (
            isinstance(result_limit, bool)
            or not isinstance(result_limit, int)
            or not 1 <= result_limit <= MAX_KNOWLEDGE_SEARCH_RESULTS
        ):
            raise RetrievalInputError("Result limit is outside the supported range.")

        active_documents = self._get_active_documents()
        if not active_documents:
            return KnowledgeSearchResponse(
                query=normalized_query,
                number_of_results=0,
                results=[],
            )

        query_vector = await self._embedding_service.embed_query(normalized_query)
        query_filter = self._active_document_filter(active_documents)
        points = await self._qdrant_store.search_similar(
            query_vector,
            limit=result_limit,
            query_filter=query_filter,
        )
        try:
            results = [
                self._to_result(point, active_documents)
                for point in points[:result_limit]
                if self._is_active_point(point, active_documents)
            ]
        except RetrievalResultError as error:
            logger.error(
                "operation=knowledge_result_validation event=failed "
                "exception_class=%s",
                type(error).__name__,
                extra={
                    "operation": "knowledge_result_validation",
                    "event": "failed",
                    "exception_class": type(error).__name__,
                },
            )
            raise
        return KnowledgeSearchResponse(
            query=normalized_query,
            number_of_results=len(results),
            results=results,
        )

    def _get_active_documents(self) -> dict[tuple[int, int], tuple[str, str]]:
        logger.info(
            "operation=knowledge_active_document_lookup event=started",
            extra={
                "operation": "knowledge_active_document_lookup",
                "event": "started",
            },
        )
        try:
            rows = self._db.execute(
                select(
                    KnowledgeDocument.id,
                    KnowledgeDocument.active_version,
                    KnowledgeDocument.document_name,
                    KnowledgeDocument.original_filename,
                ).where(
                    KnowledgeDocument.ingestion_status
                    == KnowledgeDocumentStatus.COMPLETED,
                    KnowledgeDocument.active_version.is_not(None),
                )
            ).all()
        except Exception as error:
            logger.error(
                "operation=knowledge_active_document_lookup event=failed "
                "exception_class=%s",
                type(error).__name__,
                extra={
                    "operation": "knowledge_active_document_lookup",
                    "event": "failed",
                    "exception_class": type(error).__name__,
                },
            )
            raise
        active_documents = {
            (row.id, row.active_version): (
                row.document_name,
                row.original_filename,
            )
            for row in rows
            if row.active_version is not None
        }
        logger.info(
            "operation=knowledge_active_document_lookup event=completed "
            "active_document_count=%d",
            len(active_documents),
            extra={
                "operation": "knowledge_active_document_lookup",
                "event": "completed",
                "active_document_count": len(active_documents),
            },
        )
        return active_documents

    @staticmethod
    def _active_document_filter(
        active_documents: dict[tuple[int, int], tuple[str, str]],
    ) -> models.Filter:
        return models.Filter(
            should=[
                models.Filter(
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
                for document_id, version in active_documents
            ]
        )

    @staticmethod
    def _is_active_point(
        point: models.ScoredPoint,
        active_documents: dict[tuple[int, int], tuple[str, str]],
    ) -> bool:
        payload = point.payload
        if not isinstance(payload, dict):
            return False
        document_id = payload.get("document_id")
        version = payload.get("version")
        if (
            isinstance(document_id, bool)
            or not isinstance(document_id, int)
            or isinstance(version, bool)
            or not isinstance(version, int)
        ):
            return False
        return (document_id, version) in active_documents

    @staticmethod
    def _to_result(
        point: models.ScoredPoint,
        active_documents: dict[tuple[int, int], tuple[str, str]],
    ) -> KnowledgeSearchResult:
        payload = point.payload
        if not isinstance(payload, dict):
            raise RetrievalResultError(
                "Qdrant returned invalid knowledge result metadata."
            )
        document_id = payload["document_id"]
        version = payload["version"]
        document_name, original_filename = active_documents[(document_id, version)]
        chunk_index = payload.get("chunk_index")
        text = payload.get("text")
        page_number = payload.get("page_number")
        source_metadata = payload.get("source_metadata", {})
        score = point.score
        if (
            isinstance(chunk_index, bool)
            or not isinstance(chunk_index, int)
            or chunk_index < 0
            or not isinstance(text, str)
            or not isinstance(source_metadata, dict)
            or (page_number is not None and (
                isinstance(page_number, bool)
                or not isinstance(page_number, int)
                or page_number < 1
            ))
            or isinstance(score, bool)
            or not isinstance(score, (int, float))
            or not math.isfinite(score)
        ):
            raise RetrievalResultError(
                "Qdrant returned invalid knowledge result metadata."
            )

        raw_page_numbers = source_metadata.get("page_numbers", [])
        if (
            not isinstance(raw_page_numbers, list)
            or any(
                isinstance(number, bool)
                or not isinstance(number, int)
                or number < 1
                for number in raw_page_numbers
            )
        ):
            raise RetrievalResultError(
                "Qdrant returned invalid knowledge source metadata."
            )

        raw_sources = source_metadata.get("sources", [])
        if not isinstance(raw_sources, list):
            raise RetrievalResultError(
                "Qdrant returned invalid knowledge source metadata."
            )
        sources: list[dict[str, str | int | None]] = []
        for source in raw_sources:
            if not isinstance(source, dict):
                raise RetrievalResultError(
                    "Qdrant returned invalid knowledge source metadata."
                )
            source_type = source.get("source_type")
            block_index = source.get("block_index")
            if (
                not isinstance(source_type, str)
                or (
                    block_index is not None
                    and (
                        isinstance(block_index, bool)
                        or not isinstance(block_index, int)
                        or block_index < 0
                    )
                )
            ):
                raise RetrievalResultError(
                    "Qdrant returned invalid knowledge source metadata."
                )
            sources.append(
                {
                    "source_type": source_type,
                    "block_index": block_index,
                }
            )

        sanitized_source_metadata: dict[str, object] = {
            "page_numbers": raw_page_numbers,
            "sources": sources,
        }
        return KnowledgeSearchResult(
            document_id=document_id,
            document_name=document_name,
            original_filename=original_filename,
            chunk_index=chunk_index,
            text=text,
            score=float(score),
            page_number=page_number,
            page_numbers=raw_page_numbers,
            source_metadata=sanitized_source_metadata,
        )
