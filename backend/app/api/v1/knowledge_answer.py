import logging
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.dependencies.auth import require_roles
from app.dependencies.answer_generation import get_answer_generation_service
from app.dependencies.database import get_db
from app.dependencies.embeddings import get_embedding_service
from app.dependencies.qdrant import get_qdrant_store
from app.schemas.knowledge_answer import (
    KnowledgeAnswerRequest,
    KnowledgeAnswerResponse,
)
from app.models import UserRole
from app.services.knowledge_base.answer_generation import (
    INSUFFICIENT_INFORMATION_ANSWER,
    AnswerGenerationError,
    AnswerGenerationTimeoutError,
    GeminiAnswerGenerationService,
)
from app.services.knowledge_base.embeddings import (
    EmbeddingError,
    EmbeddingTimeoutError,
    GeminiEmbeddingService,
)
from app.services.knowledge_base.qdrant_store import QdrantStore, QdrantStoreError
from app.services.knowledge_base.retrieval import (
    KnowledgeBaseRetrievalService,
    RetrievalInputError,
    RetrievalResultError,
)
from app.services.knowledge_base.sources import build_knowledge_sources

logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/knowledge",
    tags=["Knowledge Retrieval"],
    dependencies=[
        Depends(
            require_roles(
                UserRole.ADMIN,
                UserRole.SUPPORT_AGENT,
            )
        )
    ],
)
DbSession = Annotated[Session, Depends(get_db)]
EmbeddingService = Annotated[
    GeminiEmbeddingService,
    Depends(get_embedding_service),
]
KnowledgeStore = Annotated[QdrantStore, Depends(get_qdrant_store)]
AnswerGenerationService = Annotated[
    GeminiAnswerGenerationService,
    Depends(get_answer_generation_service),
]


@router.post(
    "/answer",
    response_model=KnowledgeAnswerResponse,
    summary="Answer a question using company knowledge",
    description=(
        "Requires an authenticated administrator or support agent. Answers "
        "are grounded in retrieved passages and include source metadata from "
        "the document registry."
    ),
)
async def answer_knowledge(
    request: KnowledgeAnswerRequest,
    db: DbSession,
    embedding_service: EmbeddingService,
    qdrant_store: KnowledgeStore,
    answer_generation_service: AnswerGenerationService,
) -> KnowledgeAnswerResponse:
    logger.info(
        "operation=knowledge_answer event=started",
        extra={"operation": "knowledge_answer", "event": "started"},
    )
    retrieval_service = KnowledgeBaseRetrievalService(
        db,
        embedding_service,
        qdrant_store,
        default_limit=min(settings.rag_retrieval_top_k, 20),
    )
    try:
        retrieved = await retrieval_service.search(
            request.query,
            limit=request.number_of_results,
        )
        sources = build_knowledge_sources(retrieved.results)
        if not retrieved.results:
            logger.info(
                "operation=knowledge_answer event=completed "
                "answerable=false number_of_results=0",
                extra={
                    "operation": "knowledge_answer",
                    "event": "completed",
                    "answerable": False,
                    "number_of_results": 0,
                },
            )
            return KnowledgeAnswerResponse(
                query=retrieved.query,
                answer=INSUFFICIENT_INFORMATION_ANSWER,
                answerable=False,
                number_of_results=0,
                sources=[],
            )

        generated = await answer_generation_service.generate_answer(
            retrieved.query,
            retrieved.results,
        )
        answer = (
            generated.answer
            if generated.answerable
            else INSUFFICIENT_INFORMATION_ANSWER
        )
        logger.info(
            "operation=knowledge_answer event=completed answerable=%s "
            "number_of_results=%d",
            generated.answerable,
            len(sources),
            extra={
                "operation": "knowledge_answer",
                "event": "completed",
                "answerable": generated.answerable,
                "number_of_results": len(sources),
            },
        )
        return KnowledgeAnswerResponse(
            query=retrieved.query,
            answer=answer,
            answerable=generated.answerable,
            number_of_results=len(sources),
            sources=sources,
        )
    except RetrievalInputError as error:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(error),
        ) from None
    except EmbeddingTimeoutError:
        raise HTTPException(
            status_code=status.HTTP_504_GATEWAY_TIMEOUT,
            detail="Knowledge query embedding timed out.",
        ) from None
    except EmbeddingError:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Knowledge query embedding is unavailable.",
        ) from None
    except AnswerGenerationTimeoutError:
        raise HTTPException(
            status_code=status.HTTP_504_GATEWAY_TIMEOUT,
            detail="Knowledge answer generation timed out.",
        ) from None
    except AnswerGenerationError:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Knowledge answer generation is unavailable.",
        ) from None
    except QdrantStoreError:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Knowledge search is unavailable.",
        ) from None
    except RetrievalResultError:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Knowledge search returned invalid results.",
        ) from None
    except SQLAlchemyError as error:
        logger.error(
            "operation=knowledge_answer event=failed exception_class=%s",
            type(error).__name__,
            extra={
                "operation": "knowledge_answer",
                "event": "failed",
                "exception_class": type(error).__name__,
            },
        )
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="The knowledge registry is unavailable.",
        ) from None
    except Exception as error:
        logger.error(
            "operation=knowledge_answer event=failed exception_class=%s",
            type(error).__name__,
            extra={
                "operation": "knowledge_answer",
                "event": "failed",
                "exception_class": type(error).__name__,
            },
        )
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Knowledge answer generation failed.",
        ) from None
