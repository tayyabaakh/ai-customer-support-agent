import asyncio
from typing import Annotated

from fastapi import (
    APIRouter,
    Depends,
    File,
    HTTPException,
    Path,
    Query,
    UploadFile,
    status,
)
from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.dependencies.auth import require_admin
from app.dependencies.database import get_db
from app.dependencies.embeddings import get_embedding_service
from app.dependencies.qdrant import get_qdrant_store
from app.models import KnowledgeDocument
from app.schemas.knowledge_document import (
    KnowledgeDocumentListResponse,
    KnowledgeDocumentResponse,
)
from app.services.knowledge_base.chunking import DocumentChunkingError
from app.services.knowledge_base.embeddings import (
    EmbeddingError,
    EmbeddingInputError,
    EmbeddingTimeoutError,
    GeminiEmbeddingService,
)
from app.services.knowledge_base.extraction import DocumentExtractionError
from app.services.knowledge_base.ingestion import (
    DocumentAlreadyRegisteredError,
    DocumentRegistryError,
    KnowledgeDocumentIngestionService,
)
from app.services.knowledge_base.qdrant_store import QdrantStoreError
from app.services.knowledge_base.uploads import (
    InvalidDocumentFileError,
    UnsupportedDocumentTypeError,
    UploadTooLargeError,
)
from app.services.knowledge_base.qdrant_store import QdrantStore

router = APIRouter(
    prefix="/knowledge/documents",
    tags=["Knowledge Documents"],
    dependencies=[Depends(require_admin)],
)
DbSession = Annotated[Session, Depends(get_db)]
EmbeddingService = Annotated[
    GeminiEmbeddingService,
    Depends(get_embedding_service),
]
KnowledgeStore = Annotated[QdrantStore, Depends(get_qdrant_store)]


@router.post(
    "/upload",
    response_model=KnowledgeDocumentResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Upload a knowledge document",
    description=(
        "Requires an authenticated administrator."
    ),
)
async def upload_knowledge_document(
    file: Annotated[UploadFile, File(...)],
    db: DbSession,
    embedding_service: EmbeddingService,
    qdrant_store: KnowledgeStore,
) -> KnowledgeDocument:
    service = KnowledgeDocumentIngestionService(
        db,
        embedding_service,
        qdrant_store,
        max_upload_size_bytes=settings.rag_max_upload_size_bytes,
        chunk_size=settings.rag_chunk_size,
        chunk_overlap=settings.rag_chunk_overlap,
    )
    try:
        return await asyncio.wait_for(
            service.ingest(file),
            timeout=settings.rag_ingestion_timeout_seconds,
        )
    except DocumentAlreadyRegisteredError:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A document with identical content is already registered.",
        ) from None
    except UnsupportedDocumentTypeError as error:
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail=str(error),
        ) from None
    except UploadTooLargeError as error:
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            detail=str(error),
        ) from None
    except (InvalidDocumentFileError, DocumentExtractionError) as error:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(error),
        ) from None
    except EmbeddingTimeoutError:
        raise HTTPException(
            status_code=status.HTTP_504_GATEWAY_TIMEOUT,
            detail="Document embedding timed out.",
        ) from None
    except TimeoutError:
        raise HTTPException(
            status_code=status.HTTP_504_GATEWAY_TIMEOUT,
            detail="Document ingestion timed out.",
        ) from None
    except EmbeddingInputError:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Document text could not be embedded.",
        ) from None
    except EmbeddingError:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Document embedding could not be completed.",
        ) from None
    except DocumentChunkingError:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Document text could not be split into valid chunks.",
        ) from None
    except QdrantStoreError:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Knowledge vector storage is unavailable.",
        ) from None
    except (DocumentRegistryError, SQLAlchemyError):
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="The document registry could not be updated.",
        ) from None


@router.get("", response_model=KnowledgeDocumentListResponse)
def list_knowledge_documents(
    db: DbSession,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> KnowledgeDocumentListResponse:
    total = db.execute(
        select(func.count()).select_from(KnowledgeDocument)
    ).scalar_one()
    documents = db.scalars(
        select(KnowledgeDocument)
        .order_by(
            KnowledgeDocument.created_at.desc(),
            KnowledgeDocument.id.desc(),
        )
        .offset(offset)
        .limit(limit)
    ).all()
    return KnowledgeDocumentListResponse(
        items=documents,
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/{document_id}",
    response_model=KnowledgeDocumentResponse,
)
def get_knowledge_document(
    document_id: Annotated[int, Path(gt=0)],
    db: DbSession,
) -> KnowledgeDocument:
    document = db.get(KnowledgeDocument, document_id)
    if document is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Knowledge document not found.",
        )
    return document
