from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator


class DocumentCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    filename: str
    page_count: int = Field(strict=True, gt=0)

    @field_validator("filename")
    @classmethod
    def validate_filename(cls, value: str) -> str:
        filename = value.strip()
        if not filename:
            raise ValueError("Filename cannot be empty")
        if not filename.lower().endswith(".pdf") or not filename[:-4].strip():
            raise ValueError("Provide a filename with a .pdf extension")
        return filename


class DocumentResponse(DocumentCreate):
    id: UUID
    created_at: datetime
