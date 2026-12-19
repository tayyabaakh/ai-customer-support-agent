from datetime import datetime
from typing import Annotated

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    field_validator,
)

from app.models.enums import TicketResponseDraftStatus
from app.schemas.knowledge_answer import KnowledgeAnswerSource


class TicketResponseDraftDetail(BaseModel):
    model_config = ConfigDict(from_attributes=True, extra="forbid")

    id: int
    ticket_id: int
    response_text: str
    status: TicketResponseDraftStatus
    answerable: bool
    sources: list[KnowledgeAnswerSource] = Field(
        validation_alias="source_metadata"
    )
    generated_at: datetime
    approved_at: datetime | None
    rejected_at: datetime | None
    rejection_reason: str | None
    created_at: datetime
    updated_at: datetime


class TicketResponseDraftGenerationResponse(TicketResponseDraftDetail):
    pass


class TicketResponseDraftListResponse(BaseModel):
    items: list[TicketResponseDraftDetail]
    total: int
    limit: int
    offset: int


class TicketResponseDraftApprovalRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")


class TicketResponseDraftApprovalResponse(TicketResponseDraftDetail):
    pass


class TicketResponseDraftRejectionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: Annotated[
        str,
        StringConstraints(strip_whitespace=True, min_length=1, max_length=1000),
    ] | None = None

    @field_validator("reason", mode="before")
    @classmethod
    def reject_blank_reason(cls, value: object) -> object:
        if isinstance(value, str) and not value.strip():
            raise ValueError("reason must contain non-whitespace characters.")
        return value


class TicketResponseDraftRejectionResponse(TicketResponseDraftDetail):
    pass
