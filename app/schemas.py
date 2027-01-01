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
