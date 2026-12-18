from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from app.models.enums import TicketPriority, TicketSource, TicketStatus

TicketNumber = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=64),
]
TicketSubject = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=500),
]
TicketDescription = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1),
]


class TicketCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ticket_number: TicketNumber
    customer_id: Annotated[int, Field(gt=0)]
    assigned_user_id: Annotated[int, Field(gt=0)] | None = None
    subject: TicketSubject
    description: TicketDescription
    status: TicketStatus = TicketStatus.OPEN
    priority: TicketPriority = TicketPriority.MEDIUM
    source: TicketSource = TicketSource.MANUAL


class TicketUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    subject: TicketSubject | None = None
    description: TicketDescription | None = None
    assigned_user_id: Annotated[int, Field(gt=0)] | None = None
    status: TicketStatus | None = None
    priority: TicketPriority | None = None
    source: TicketSource | None = None

    @model_validator(mode="after")
    def validate_patch_fields(self) -> "TicketUpdate":
        if not self.model_fields_set:
            raise ValueError("At least one ticket field must be provided.")

        nullable_fields = {"assigned_user_id"}
        for field_name in self.model_fields_set - nullable_fields:
            if getattr(self, field_name) is None:
                raise ValueError(f"{field_name} cannot be null.")

        return self


class TicketRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    ticket_number: str
    customer_id: int
    assigned_user_id: int | None
    subject: str
    description: str
    status: TicketStatus
    priority: TicketPriority
    source: TicketSource
    created_at: datetime
    updated_at: datetime
    resolved_at: datetime | None


class TicketListResponse(BaseModel):
    items: list[TicketRead]
    total: int
    limit: int
    offset: int
