import hashlib
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from threading import Lock
from uuid import UUID, uuid4

from app.schemas import DocumentResponse
from app.services.pdf_extractor import ExtractionResult


class DuplicatePDFError(ValueError):
    """The same bytes are already registered in this session."""


@dataclass(frozen=True)
class StoredDocument:
    metadata: DocumentResponse
    extraction: ExtractionResult
    digest: str


class DocumentStore:
    """One application session with persistent originals and temporary indexes."""

    def __init__(self, directory: Path) -> None:
        self.directory = directory
        self._documents: dict[UUID, StoredDocument] = {}
        self._hashes: dict[str, UUID] = {}
        self._lock = Lock()

    def check_content(self, data: bytes) -> str:
        digest = hashlib.sha256(data).hexdigest()
        with self._lock:
            if digest in self._hashes:
                raise DuplicatePDFError("This PDF has already been uploaded.")
        return digest

    def save(
        self, name: str, data: bytes, digest: str, result: ExtractionResult
    ) -> DocumentResponse:
        metadata = DocumentResponse(
            id=uuid4(),
            filename=name,
            file_size_bytes=len(data),
            page_count=result.page_count,
            total_character_count=result.total_character_count,
            created_at=datetime.now(timezone.utc),
        )
        path = self.directory / f"{metadata.id}.pdf"
        self.directory.mkdir(parents=True, exist_ok=True)
        with self._lock:
            # Recheck at publication in case another writer finished first.
            if digest in self._hashes:
                raise DuplicatePDFError("This PDF has already been uploaded.")
            # Exclusive creation must succeed before we own the path for cleanup.
            output = path.open("xb")
            try:
                with output:
                    if output.write(data) != len(data):
                        raise OSError("Incomplete PDF write")
                self._documents[metadata.id] = StoredDocument(metadata, result, digest)
                self._hashes[digest] = metadata.id
            except Exception:
                self._documents.pop(metadata.id, None)
                self._hashes.pop(digest, None)
                path.unlink(missing_ok=True)
                raise
        return metadata

    def list_metadata(self) -> list[DocumentResponse]:
        with self._lock:
            return [item.metadata for item in self._documents.values()]

    def get(self, document_id: UUID) -> StoredDocument | None:
        with self._lock:
            return self._documents.get(document_id)

    def delete(self, document_id: UUID) -> bool:
        with self._lock:
            item = self._documents.get(document_id)
            if item is None:
                return False
            (self.directory / f"{document_id}.pdf").unlink(missing_ok=True)
            del self._hashes[item.digest]
            del self._documents[document_id]
            return True
