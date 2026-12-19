from typing import Any

from pydantic import BaseModel, Field, field_validator

MAX_KNOWLEDGE_QUERY_LENGTH = 2000
MAX_KNOWLEDGE_SEARCH_RESULTS = 20


class KnowledgeSearchRequest(BaseModel):
    query: str = Field(min_length=1, max_length=MAX_KNOWLEDGE_QUERY_LENGTH)
    limit: int | None = Field(
        default=None,
        ge=1,
        le=MAX_KNOWLEDGE_SEARCH_RESULTS,
    )

    @field_validator("query", mode="before")
    @classmethod
    def strip_query(cls, value: Any) -> Any:
        return value.strip() if isinstance(value, str) else value


class KnowledgeSearchResult(BaseModel):
    document_id: int
    document_name: str
    original_filename: str
    chunk_index: int
    text: str
    score: float
    page_number: int | None
    page_numbers: list[int]
    source_metadata: dict[str, Any]


class KnowledgeSearchResponse(BaseModel):
    query: str
    number_of_results: int
    results: list[KnowledgeSearchResult]
