import logging
from collections.abc import AsyncIterator

from qdrant_client import AsyncQdrantClient

from app.core.config import settings
from app.services.knowledge_base.qdrant_store import (
    QdrantConfigurationError,
    QdrantStore,
)

logger = logging.getLogger(__name__)


async def get_qdrant_store() -> AsyncIterator[QdrantStore]:
    logger.info(
        "operation=qdrant_client_creation event=started",
        extra={"operation": "qdrant_client_creation", "event": "started"},
    )
    try:
        if settings.qdrant_url is None or settings.qdrant_api_key is None:
            raise QdrantConfigurationError(
                "Qdrant URL and API key must be configured."
            )
        client = AsyncQdrantClient(
            url=str(settings.qdrant_url),
            api_key=settings.qdrant_api_key.get_secret_value(),
        )
    except Exception as error:
        logger.error(
            "operation=qdrant_client_creation event=failed exception_class=%s",
            type(error).__name__,
            extra={
                "operation": "qdrant_client_creation",
                "event": "failed",
                "exception_class": type(error).__name__,
            },
        )
        raise
    logger.info(
        "operation=qdrant_client_creation event=completed",
        extra={"operation": "qdrant_client_creation", "event": "completed"},
    )

    try:
        logger.info(
            "operation=qdrant_collection_validation event=started",
            extra={
                "operation": "qdrant_collection_validation",
                "event": "started",
            },
        )
        try:
            store = QdrantStore(
                client,
                collection_name=settings.qdrant_collection_name,
                vector_dimensions=settings.gemini_embedding_dimensions,
            )
            await store.ensure_collection()
        except Exception as error:
            logger.error(
                "operation=qdrant_collection_validation event=failed "
                "exception_class=%s",
                type(error).__name__,
                extra={
                    "operation": "qdrant_collection_validation",
                    "event": "failed",
                    "exception_class": type(error).__name__,
                },
            )
            raise
        logger.info(
            "operation=qdrant_collection_validation event=completed",
            extra={
                "operation": "qdrant_collection_validation",
                "event": "completed",
            },
        )
        yield store
    finally:
        logger.info(
            "operation=qdrant_dependency_cleanup event=started",
            extra={
                "operation": "qdrant_dependency_cleanup",
                "event": "started",
            },
        )
        try:
            await client.close()
        except Exception as error:
            logger.error(
                "operation=qdrant_dependency_cleanup event=failed "
                "exception_class=%s",
                type(error).__name__,
                extra={
                    "operation": "qdrant_dependency_cleanup",
                    "event": "failed",
                    "exception_class": type(error).__name__,
                },
            )
            raise
        logger.info(
            "operation=qdrant_dependency_cleanup event=completed",
            extra={
                "operation": "qdrant_dependency_cleanup",
                "event": "completed",
            },
        )
