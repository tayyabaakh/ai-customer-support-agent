import logging
from collections.abc import AsyncIterator

from fastapi import HTTPException, status

from app.services.knowledge_base.answer_generation import (
    AnswerGenerationError,
    GeminiAnswerGenerationService,
)

logger = logging.getLogger(__name__)


async def get_answer_generation_service(
) -> AsyncIterator[GeminiAnswerGenerationService]:
    logger.info(
        "operation=gemini_answer_client_creation event=started",
        extra={
            "operation": "gemini_answer_client_creation",
            "event": "started",
        },
    )
    try:
        service = GeminiAnswerGenerationService()
    except AnswerGenerationError as error:
        logger.error(
            "operation=gemini_answer_client_creation event=failed "
            "exception_class=%s",
            type(error).__name__,
            extra={
                "operation": "gemini_answer_client_creation",
                "event": "failed",
                "exception_class": type(error).__name__,
            },
        )
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Knowledge answer generation is unavailable.",
        ) from None
    except Exception as error:
        logger.error(
            "operation=gemini_answer_client_creation event=failed "
            "exception_class=%s",
            type(error).__name__,
            extra={
                "operation": "gemini_answer_client_creation",
                "event": "failed",
                "exception_class": type(error).__name__,
            },
        )
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Knowledge answer generation is unavailable.",
        ) from None
    logger.info(
        "operation=gemini_answer_client_creation event=completed",
        extra={
            "operation": "gemini_answer_client_creation",
            "event": "completed",
        },
    )

    try:
        yield service
    finally:
        logger.info(
            "operation=gemini_answer_client_cleanup event=started",
            extra={
                "operation": "gemini_answer_client_cleanup",
                "event": "started",
            },
        )
        try:
            await service.aclose()
        except Exception as error:
            logger.error(
                "operation=gemini_answer_client_cleanup event=failed "
                "exception_class=%s",
                type(error).__name__,
                extra={
                    "operation": "gemini_answer_client_cleanup",
                    "event": "failed",
                    "exception_class": type(error).__name__,
                },
            )
            raise
        logger.info(
            "operation=gemini_answer_client_cleanup event=completed",
            extra={
                "operation": "gemini_answer_client_cleanup",
                "event": "completed",
            },
        )
