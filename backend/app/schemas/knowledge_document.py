from datetime import datetime

from pydantic import BaseModel, ConfigDict

from app.models import KnowledgeDocumentStatus


class KnowledgeDocumentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    document_name: str
    original_filename: str
    file_type: str
    file_size: int
    ingestion_status: KnowledgeDocumentStatus
    active_version: int | None
    created_at: datetime
    updated_at: datetime


class KnowledgeDocumentListResponse(BaseModel):
    items: list[KnowledgeDocumentResponse]
    total: int
    limit: int
    offset: int
