import asyncio
import logging
import uuid

from fastapi import UploadFile
from qdrant_client import models
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.models import KnowledgeDocument, KnowledgeDocumentStatus
from app.services.knowledge_base.chunking import chunk_document
from app.services.knowledge_base.embeddings import (
    EmbeddingResponseError,
    GeminiEmbeddingService,
)
from app.services.knowledge_base.extraction import extract_document
from app.services.knowledge_base.qdrant_store import QdrantStore
from app.services.knowledge_base.uploads import PreparedUpload, prepare_upload

logger = logging.getLogger(__name__)
POINT_ID_NAMESPACE = uuid.UUID("88f3f46e-2037-49b0-98e0-8d85c93c7648")


class DocumentAlreadyRegisteredError(RuntimeError):
    """Raised when an upload duplicates an existing content hash."""


class DocumentRegistryError(RuntimeError):
    """Raised when the document registry cannot be updated."""


def stable_point_id(document_id: int, version: int, chunk_index: int) -> str:
    if document_id <= 0 or version <= 0 or chunk_index < 0:
        raise ValueError("Invalid document, version, or chunk identifier.")
    identifier = (
        f"knowledge-document:{document_id}:version:{version}:chunk:{chunk_index}"
    )
    return str(uuid.uuid5(POINT_ID_NAMESPACE, identifier))


class KnowledgeDocumentIngestionService:
    def __init__(
        self,
        db: Session,
        embedding_service: GeminiEmbeddingService,
        qdrant_store: QdrantStore,
        *,
        max_upload_size_bytes: int,
        chunk_size: int,
        chunk_overlap: int,
    ) -> None:
        self._db = db
        self._embedding_service = embedding_service
        self._qdrant_store = qdrant_store
        self._max_upload_size_bytes = max_upload_size_bytes
        self._chunk_size = chunk_size
        self._chunk_overlap = chunk_overlap

    async def ingest(self, upload: UploadFile) -> KnowledgeDocument:
        prepared = await prepare_upload(
            upload,
            max_upload_size_bytes=self._max_upload_size_bytes,
        )
        try:
            document, is_retry = self._create_or_claim_record(prepared)
            if is_retry:
                try:
                    await self._qdrant_store.delete_document_version(
                        document_id=document.id,
                        version=1,
                    )
                except asyncio.CancelledError:
                    self._mark_failed(document.id)
                    raise
                except Exception:
                    self._mark_failed(document.id)
                    raise
            return await self._process_document(document, prepared)
        finally:
            prepared.close()

    def _create_or_claim_record(
        self,
        upload: PreparedUpload,
    ) -> tuple[KnowledgeDocument, bool]:
        existing = self._db.scalar(
            select(KnowledgeDocument).where(
                KnowledgeDocument.content_hash == upload.content_hash
            )
        )
        if existing is not None:
            if (
                existing.ingestion_status is not KnowledgeDocumentStatus.FAILED
                or existing.active_version is not None
            ):
                raise DocumentAlreadyRegisteredError(
                    "A document with identical content is already registered."
                )
            try:
                claim = self._db.execute(
                    update(KnowledgeDocument)
                    .where(
                        KnowledgeDocument.id == existing.id,
                        KnowledgeDocument.ingestion_status
                        == KnowledgeDocumentStatus.FAILED,
                        KnowledgeDocument.active_version.is_(None),
                    )
                    .values(
                        ingestion_status=KnowledgeDocumentStatus.PROCESSING,
                        updated_at=func.now(),
                    )
                )
                if claim.rowcount != 1:
                    self._db.rollback()
                    raise DocumentAlreadyRegisteredError(
                        "A document with identical content is already registered."
                    )
                self._db.commit()
                self._db.refresh(existing)
                self._db.commit()
            except DocumentAlreadyRegisteredError:
                raise
            except SQLAlchemyError:
                self._db.rollback()
                raise DocumentRegistryError(
                    "The document registry could not claim a retry."
                ) from None
            return existing, True

        document = KnowledgeDocument(
            document_name=upload.filename.rsplit(".", maxsplit=1)[0],
            original_filename=upload.filename,
            content_hash=upload.content_hash,
            file_type=upload.file_type,
            file_size=upload.file_size,
            ingestion_status=KnowledgeDocumentStatus.PENDING,
            active_version=None,
        )
        self._db.add(document)
        try:
            self._db.commit()
            self._db.refresh(document)
        except IntegrityError:
            self._db.rollback()
            existing = self._db.scalar(
                select(KnowledgeDocument).where(
                    KnowledgeDocument.content_hash == upload.content_hash
                )
            )
            if existing is not None:
                raise DocumentAlreadyRegisteredError(
                    "A document with identical content is already registered."
                ) from None
            raise DocumentRegistryError(
                "The document registry could not create a record."
            ) from None
        except SQLAlchemyError:
            self._db.rollback()
            if document.id is not None:
                self._mark_failed(document.id)
            raise DocumentRegistryError(
                "The document registry could not create a record."
            ) from None
        return document, False

    async def _process_document(
        self,
        document: KnowledgeDocument,
        upload: PreparedUpload,
    ) -> KnowledgeDocument:
        version = 1
        vector_write_started = False
        point_ids: list[str] = []
        try:
            document.ingestion_status = KnowledgeDocumentStatus.PROCESSING
            self._db.commit()

            segments = extract_document(upload)
            chunks = await chunk_document(
                segments,
                self._embedding_service.count_tokens,
                chunk_size=self._chunk_size,
                overlap=self._chunk_overlap,
            )
            vectors = await self._embedding_service.embed_documents(
                [chunk.text for chunk in chunks]
            )
            if len(vectors) != len(chunks):
                raise EmbeddingResponseError(
                    "Gemini returned an incomplete embedding response."
                )

            points = []
            for chunk, vector in zip(chunks, vectors, strict=True):
                point_id = stable_point_id(
                    document.id,
                    version,
                    chunk.chunk_index,
                )
                point_ids.append(point_id)
                payload: dict[str, object] = {
                    "document_id": document.id,
                    "version": version,
                    "chunk_index": chunk.chunk_index,
                    "document_name": document.document_name,
                    "original_filename": document.original_filename,
                    "content_hash": document.content_hash,
                    "text": chunk.text,
                    "page_number": chunk.page_number,
                    "source_metadata": chunk.source_metadata,
                }
                points.append(
                    models.PointStruct(
                        id=point_id,
                        vector=vector,
                        payload=payload,
                    )
                )

            vector_write_started = True
            await self._qdrant_store.upsert_points(points)
            await self._qdrant_store.verify_points(point_ids)

            document.ingestion_status = KnowledgeDocumentStatus.COMPLETED
            document.active_version = version
            self._db.commit()
            self._db.refresh(document)
            return document
        except asyncio.CancelledError:
            await self._recover_failed_ingestion(
                document.id,
                version,
                vector_write_started,
            )
            raise
        except Exception:
            await self._recover_failed_ingestion(
                document.id,
                version,
                vector_write_started,
            )
            raise

    async def _recover_failed_ingestion(
        self,
        document_id: int,
        version: int,
        vector_write_started: bool,
    ) -> None:
        try:
            self._db.rollback()
        except SQLAlchemyError:
            logger.error(
                "Could not roll back knowledge document %s after ingestion failure.",
                document_id,
            )
        if vector_write_started:
            try:
                await self._qdrant_store.delete_document_version(
                    document_id=document_id,
                    version=version,
                )
            except Exception:
                logger.error(
                    "Could not clean up knowledge vectors for document %s version %s.",
                    document_id,
                    version,
                )
        self._mark_failed(document_id)

    def _mark_failed(self, document_id: int) -> None:
        try:
            document = self._db.get(KnowledgeDocument, document_id)
            if document is None:
                return
            document.ingestion_status = KnowledgeDocumentStatus.FAILED
            document.active_version = None
            self._db.commit()
        except SQLAlchemyError:
            self._db.rollback()
            logger.error(
                "Could not mark knowledge document %s as failed.",
                document_id,
            )
