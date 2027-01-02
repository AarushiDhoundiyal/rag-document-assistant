import hashlib
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from threading import Lock
from uuid import UUID, uuid4

from app.services.chunking import Chunk
from app.services.embeddings import Encoder, RetrievalError
from app.services.retrieval import FlatIndex
from app.schemas import DocumentResponse
from app.services.pdf_extractor import ExtractionResult


class DuplicatePDFError(ValueError):
    """The same bytes are already registered in this session."""


@dataclass(frozen=True)
class StoredDocument:
    metadata: DocumentResponse
    extraction: ExtractionResult
    digest: str
    chunks: list[Chunk]


class DocumentStore:
    """One application session with persistent originals and temporary indexes."""

    def __init__(self, directory: Path, encoder: Encoder) -> None:
        self.directory = directory
        self.encoder = encoder
        self.index_dir = directory.parent / "indexes"
        self.index = FlatIndex([], encoder.encode([]), encoder.signature)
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
        chunks, vectors = self.encoder.prepare(metadata.id, result)
        path = self.directory / f"{metadata.id}.pdf"
        self.directory.mkdir(parents=True, exist_ok=True)
        with self._lock:
            # Recheck at publication in case another writer finished first.
            if digest in self._hashes:
                raise DuplicatePDFError("This PDF has already been uploaded.")
            self._ensure_index()
            candidate = self.index.updated(self.encoder, chunks, vectors)
            # Exclusive creation must succeed before we own the path for cleanup.
            output = path.open("xb")
            try:
                with output:
                    if output.write(data) != len(data):
                        raise OSError("Incomplete PDF write")
                candidate.persist(self.index_dir)
                self._documents[metadata.id] = StoredDocument(metadata, result, digest, chunks)
                self._hashes[digest] = metadata.id
            except Exception:
                candidate.discard()
                self._documents.pop(metadata.id, None)
                self._hashes.pop(digest, None)
                path.unlink(missing_ok=True)
                raise
            self._publish(candidate)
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
            self._ensure_index()
            candidate = self.index.updated(self.encoder, [], self.encoder.encode([]), document_id)
            candidate.persist(self.index_dir)
            try:
                (self.directory / f"{document_id}.pdf").unlink(missing_ok=True)
            except OSError:
                candidate.discard()
                raise
            self._publish(candidate)
            del self._hashes[item.digest]
            del self._documents[document_id]
            return True

    def _publish(self, candidate: FlatIndex) -> None:
        previous, self.index = self.index, candidate
        previous.discard()

    def rebuild(self) -> None:
        with self._lock:
            self._rebuild()

    def _rebuild(self) -> None:
        chunks = [c for item in self._documents.values() for c in item.chunks]
        vectors = self.encoder.encode([c.text for c in chunks])
        candidate = FlatIndex(chunks, vectors, self.encoder.signature)
        candidate.persist(self.index_dir)
        self._publish(candidate)

    def _ensure_index(self) -> None:
        if self.index.signature != self.encoder.signature:
            self._rebuild()
        elif self.index.index.ntotal != len(self.index.chunks):
            try:
                self.index.restore(self.encoder.signature)
            except (OSError, ValueError, RetrievalError):
                self._rebuild()

    def search(self, query: str, top_k: int, selected: set[UUID]):
        with self._lock:
            if not self._documents:
                return []
            self._ensure_index()
            vector = self.encoder.encode([query])
            hits = self.index.search(vector, top_k, selected)
            return [
                dict(chunk_id=c.id, document_id=c.document_id,
                     filename=self._documents[c.document_id].metadata.filename,
                     page_number=c.page_number, text=c.text, score=score)
                for c, score in hits
            ]
