from datetime import datetime

from pydantic import BaseModel, ConfigDict

from app.models.enums import TicketPriority
from app.schemas.classification import (
    ExtractedEntity,
    TicketCategory,
    TicketIntent,
    TicketSentiment,
    TicketUrgency,
)


class TicketClassificationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    ticket_id: int
    intent: TicketIntent
    category: TicketCategory
    sentiment: TicketSentiment
    urgency: TicketUrgency
    priority: TicketPriority
    confidence: float
    extracted_entities: list[ExtractedEntity]
    reasoning_summary: str
    suggested_action: str
    model_name: str
    prompt_version: str
    created_at: datetime


class TicketClassificationListResponse(BaseModel):
    items: list[TicketClassificationResponse]
    total: int
    limit: int
    offset: int
