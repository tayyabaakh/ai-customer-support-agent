from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.schemas.knowledge_search import (
    MAX_KNOWLEDGE_QUERY_LENGTH,
    MAX_KNOWLEDGE_SEARCH_RESULTS,
)


class KnowledgeAnswerRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    query: str = Field(
        min_length=1,
        max_length=MAX_KNOWLEDGE_QUERY_LENGTH,
        description="The customer's question about company policies or products.",
    )
    number_of_results: int | None = Field(
        default=None,
        ge=1,
        le=MAX_KNOWLEDGE_SEARCH_RESULTS,
        description="Maximum number of passages to retrieve; defaults to settings.",
    )

    @field_validator("query", mode="before")
    @classmethod
    def strip_query(cls, value: Any) -> Any:
        return value.strip() if isinstance(value, str) else value


class KnowledgeAnswerSource(BaseModel):
    model_config = ConfigDict(extra="forbid")

    document_id: int = Field(gt=0)
    document_name: str
    original_filename: str | None
    chunk_index: int = Field(ge=0)
    page_number: int | None = Field(default=None, ge=1)
    page_numbers: list[int] = Field(default_factory=list)
    score: float = Field(allow_inf_nan=False)


class KnowledgeAnswerResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    query: str
    answer: str = Field(min_length=1, max_length=4000)
    answerable: bool
    number_of_results: int = Field(ge=0)
    sources: list[KnowledgeAnswerSource]
