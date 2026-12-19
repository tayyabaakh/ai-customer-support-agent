from collections.abc import AsyncIterator
from app.core.config import settings
from fastapi import HTTPException, status

from app.services.gemini_provider import (
    ClassificationProviderError,
    GeminiClassificationProvider,
)


async def get_classification_provider() -> AsyncIterator[GeminiClassificationProvider]:
    try:
        provider = GeminiClassificationProvider(
    timeout_seconds=settings.gemini_timeout_seconds
)
    except ClassificationProviderError:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Ticket classification could not be completed.",
        ) from None

    try:
        yield provider
    finally:
        await provider.aclose()
