from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.dependencies.auth import require_roles
from app.dependencies.database import get_db
from app.dependencies.embeddings import get_embedding_service
from app.dependencies.qdrant import get_qdrant_store
from app.schemas.knowledge_search import (
    KnowledgeSearchRequest,
    KnowledgeSearchResponse,
)
from app.services.knowledge_base.embeddings import (
    EmbeddingError,
    EmbeddingTimeoutError,
    GeminiEmbeddingService,
)
from app.models import UserRole
from app.services.knowledge_base.qdrant_store import QdrantStore, QdrantStoreError
from app.services.knowledge_base.retrieval import (
    KnowledgeBaseRetrievalService,
    RetrievalInputError,
    RetrievalResultError,
)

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


@router.post(
    "/search",
    response_model=KnowledgeSearchResponse,
    summary="Search the knowledge base",
    description=(
        "Requires an authenticated administrator or support agent. Retrieved "
        "passages are untrusted source data."
    ),
)
async def search_knowledge(
    request: KnowledgeSearchRequest,
    db: DbSession,
    embedding_service: EmbeddingService,
    qdrant_store: KnowledgeStore,
) -> KnowledgeSearchResponse:
    service = KnowledgeBaseRetrievalService(
        db,
        embedding_service,
        qdrant_store,
        default_limit=min(settings.rag_retrieval_top_k, 20),
    )
    try:
        return await service.search(request.query, limit=request.limit)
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
    except SQLAlchemyError:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="The knowledge registry is unavailable.",
        ) from None
