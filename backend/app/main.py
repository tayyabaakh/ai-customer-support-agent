
from collections.abc import Awaitable, Callable
import logging

from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.responses import JSONResponse
from starlette.responses import Response

from app.api import api_router
from app.core.config import settings
from app.services.knowledge_base.embeddings import (
    EmbeddingError,
    EmbeddingTimeoutError,
)
from app.services.knowledge_base.qdrant_store import QdrantStoreError

logger = logging.getLogger(__name__)

app = FastAPI(
    title=settings.app_name,
    description="Backend API for an intelligent customer support platform.",
    version=settings.api_version,
)
app.include_router(api_router)


@app.exception_handler(RequestValidationError)
async def handle_request_validation_error(
    request: Request,
    error: RequestValidationError,
):
    if request.url.path == "/api/v1/auth/login":
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            content={"detail": "Invalid login request."},
        )
    return await request_validation_exception_handler(request, error)


@app.middleware("http")
async def log_knowledge_search_request(
    request: Request,
    call_next: Callable[[Request], Awaitable[Response]],
) -> Response:
    if request.method == "POST" and request.url.path in {
        "/api/v1/knowledge/search",
        "/api/v1/knowledge/answer",
    }:
        operation = (
            "knowledge_answer_request"
            if request.url.path == "/api/v1/knowledge/answer"
            else "knowledge_search_request"
        )
        logger.info(
            "operation=%s event=received",
            operation,
            extra={
                "operation": operation,
                "event": "received",
            },
        )
    return await call_next(request)


@app.exception_handler(EmbeddingError)
async def handle_embedding_service_error(_request, error: EmbeddingError):
    if isinstance(error, EmbeddingTimeoutError):
        return JSONResponse(
            status_code=status.HTTP_504_GATEWAY_TIMEOUT,
            content={"detail": "Embedding service timed out."},
        )
    return JSONResponse(
        status_code=status.HTTP_502_BAD_GATEWAY,
        content={"detail": "Embedding service is unavailable."},
    )


@app.exception_handler(QdrantStoreError)
async def handle_qdrant_service_error(_request, _error: QdrantStoreError):
    return JSONResponse(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        content={"detail": "Knowledge vector service is unavailable."},
    )


@app.get("/")
async def root():
    return {
        "message": "AI Customer Support & Resolution Agent API",
        "status": "running",
    }


@app.get("/health")
async def health_check():
    return {
        "status": "healthy",
        "application": "AI Customer Support Agent",
    }
