import logging
from collections.abc import AsyncIterator

from app.services.knowledge_base.embeddings import GeminiEmbeddingService

logger = logging.getLogger(__name__)


async def get_embedding_service() -> AsyncIterator[GeminiEmbeddingService]:
    logger.info(
        "operation=gemini_client_creation event=started",
        extra={"operation": "gemini_client_creation", "event": "started"},
    )
    try:
        service = GeminiEmbeddingService()
    except Exception as error:
        logger.error(
            "operation=gemini_client_creation event=failed exception_class=%s",
            type(error).__name__,
            extra={
                "operation": "gemini_client_creation",
                "event": "failed",
                "exception_class": type(error).__name__,
            },
        )
        raise
    logger.info(
        "operation=gemini_client_creation event=completed",
        extra={"operation": "gemini_client_creation", "event": "completed"},
    )
    try:
        yield service
    finally:
        logger.info(
            "operation=gemini_dependency_cleanup event=started",
            extra={
                "operation": "gemini_dependency_cleanup",
                "event": "started",
            },
        )
        try:
            await service.aclose()
        except Exception as error:
            logger.error(
                "operation=gemini_dependency_cleanup event=failed "
                "exception_class=%s",
                type(error).__name__,
                extra={
                    "operation": "gemini_dependency_cleanup",
                    "event": "failed",
                    "exception_class": type(error).__name__,
                },
            )
            raise
        logger.info(
            "operation=gemini_dependency_cleanup event=completed",
            extra={
                "operation": "gemini_dependency_cleanup",
                "event": "completed",
            },
        )
