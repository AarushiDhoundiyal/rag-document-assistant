from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field


class DocumentResponse(BaseModel):
    id: UUID
    filename: str = Field(min_length=1)
    file_size_bytes: int = Field(gt=0)
    page_count: int = Field(gt=0)
    total_character_count: int = Field(ge=0, description="Raw Unicode character count")
    created_at: datetime
    status: Literal["processed"] = "processed"


class PageResponse(BaseModel):
    page_number: int = Field(gt=0)
    text: str = Field(description="Cleaned text, empty for a blank page")


class SearchRequest(BaseModel):
    model_config = {"extra": "forbid", "str_strip_whitespace": True}
    query: str = Field(min_length=1, max_length=4096)
    top_k: int = Field(default=3, ge=1, le=100, strict=True)
    document_ids: list[UUID] = Field(default_factory=list)


class SearchHit(BaseModel):
    chunk_id: UUID
    document_id: UUID
    filename: str
    page_number: int
    text: str
    score: float


class SearchResponse(BaseModel):
    results: list[SearchHit]
    latency_ms: float
