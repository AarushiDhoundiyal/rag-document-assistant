import hashlib
import logging
import os
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from threading import Lock, RLock
from uuid import UUID, uuid4

from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from app.database import ChunkRow, Database, Document, Page, Snapshot
from app.schemas import DocumentResponse, PageResponse
from app.services.chunking import DEFAULT, Chunk
from app.services.embeddings import Encoder, RetrievalError
from app.services.pdf_extractor import ExtractionResult
from app.services.retrieval import FlatIndex


class MissingDocumentError(LookupError):
    """At least one selected document is absent."""


class EmptyIndexError(LookupError):
    """There is no indexed evidence."""


class DuplicatePDFError(ValueError):
    """The same bytes are already registered."""


@dataclass(frozen=True)
class StoredDocument:
    metadata: DocumentResponse
    pages: list[PageResponse]
    chunks: list[Chunk]


def read_chunks(session: Session, document_id: UUID | None = None) -> list[Chunk]:
    query = select(ChunkRow).order_by(ChunkRow.sequence)
    if document_id is not None:
        query = query.where(ChunkRow.document_id == document_id)
    return [Chunk(c.id, c.document_id, c.page_number, c.position, c.start, c.end,
                  c.token_count, c.text) for c in session.scalars(query)]


def register_snapshot(session: Session, candidate: FlatIndex) -> None:
    session.execute(delete(Snapshot))
    if candidate.path:
        session.add(Snapshot(id=1, generation=UUID(candidate.path.stem),
                             checksum=candidate.checksum, signature=candidate.signature))


class DocumentStore:
    """SQLite owns document state. FAISS is a replaceable search cache."""

    def __init__(self, directory: Path, encoder: Encoder) -> None:
        self.directory = directory
        self.encoder = encoder
        self.index_dir = directory.parent / "indexes"
        self.db = Database(directory.with_name(directory.name + ".sqlite3"))
        self._lock = RLock()
        self.turn_lock = Lock()
        self.index = FlatIndex([], encoder.encode([]), encoder.signature)
        self._load_catalog()

    def _load_catalog(self) -> None:
        with self.db.session() as session:
            chunks = read_chunks(session)
            snapshot = session.get(Snapshot, 1)
        if not chunks:
            self.index = FlatIndex([], self.encoder.encode([]), self.encoder.signature)
            return
        if snapshot and snapshot.signature == self.encoder.signature:
            path = self.index_dir / f"{snapshot.generation}.flat"
            try:
                self.index = FlatIndex.load(chunks, self.encoder.signature, path, snapshot.checksum)
                return
            except (OSError, ValueError, RetrievalError):
                logging.warning("Invalid index snapshot. Rebuilding from SQLite.")
        self.rebuild()

    def check_content(self, data: bytes) -> str:
        digest = hashlib.sha256(data).hexdigest()
        with self.db.session() as session:
            if session.scalar(select(Document.id).where(Document.digest == digest)):
                raise DuplicatePDFError("This PDF has already been uploaded.")
        return digest

    def save(self, name: str, data: bytes, digest: str, result: ExtractionResult,
             *, legacy_id: UUID | None = None) -> DocumentResponse:
        document_id = legacy_id or uuid4()
        path = self.directory / f"{document_id}.pdf"
        created = datetime.now(timezone.utc)
        if legacy_id:
            created = datetime.fromtimestamp(path.stat().st_mtime, timezone.utc)
        metadata = DocumentResponse(
            id=document_id, filename=name, file_size_bytes=len(data),
            page_count=result.page_count, total_character_count=result.total_character_count,
            created_at=created,
        )
        chunks, vectors = self.encoder.prepare(document_id, result)
        self.directory.mkdir(parents=True, exist_ok=True)
        with self._lock:
            with self.db.session() as session:
                if session.scalar(select(Document.id).where(Document.digest == digest)):
                    raise DuplicatePDFError("This PDF has already been uploaded.")
            self._ensure_index()
            candidate = self.index.updated(self.encoder, chunks, vectors)
            created_file = False
            try:
                if legacy_id is None:
                    with path.open("xb") as output:
                        created_file = True
                        if output.write(data) != len(data):
                            raise OSError("Incomplete PDF write")
                candidate.persist(self.index_dir)
                with self.db.session.begin() as session:
                    session.add(Document(**metadata.model_dump(exclude={"created_at"}),
                                         created_at=created.isoformat(), digest=digest,
                                         chunk_count=len(chunks), chunk_config=asdict(DEFAULT),
                                         embedding=self.encoder.signature))
                    session.flush()
                    session.add_all(Page(document_id=document_id, page_number=p.page_number,
                                         raw_text=p.text, cleaned_text=p.cleaned_text)
                                    for p in result.pages)
                    session.flush()
                    session.add_all(ChunkRow(**asdict(chunk)) for chunk in chunks)
                    register_snapshot(session, candidate)
            except Exception:
                candidate.discard()
                if created_file:
                    path.unlink(missing_ok=True)
                raise
            self._publish(candidate)
        return metadata

    def list_metadata(self) -> list[DocumentResponse]:
        with self.db.session() as session:
            return [DocumentResponse.model_validate(row, from_attributes=True)
                    for row in session.scalars(select(Document).order_by(Document.created_at))]

    def get(self, document_id: UUID) -> StoredDocument | None:
        with self._lock, self.db.session() as session:
            row = session.get(Document, document_id)
            if row is None:
                return None
            pages = session.scalars(select(Page).where(Page.document_id == document_id)
                                    .order_by(Page.page_number))
            return StoredDocument(DocumentResponse.model_validate(row, from_attributes=True),
                                  [PageResponse(page_number=p.page_number, text=p.cleaned_text)
                                   for p in pages], read_chunks(session, document_id))

    def delete(self, document_id: UUID) -> bool:
        with self._lock:
            self._ensure_index()
            with self.db.session() as session:
                if not session.get(Document, document_id):
                    return False
            candidate = self.index.updated(self.encoder, [], self.encoder.encode([]), document_id)
            candidate.persist(self.index_dir)
            path = self.directory / f"{document_id}.pdf"
            backup = self.directory / f".{uuid4()}.pending"
            linked = False
            try:
                with self.db.session.begin() as session:
                    session.execute(delete(Document).where(Document.id == document_id))
                    register_snapshot(session, candidate)
                    session.flush()
                    # Keep the original inode available until the SQL commit succeeds.
                    if path.exists():
                        os.link(path, backup)
                        linked = True
                        path.unlink()
            except Exception:
                candidate.discard()
                if linked:
                    if path.exists():
                        os.remove(backup)
                    else:
                        os.rename(backup, path)
                raise
            self._publish(candidate)
            if linked:
                try:
                    backup.unlink()
                except OSError:
                    logging.exception("Could not remove pending PDF backup")
            return True

    def _publish(self, candidate: FlatIndex) -> None:
        previous, self.index = self.index, candidate
        previous.discard()

    def rebuild(self) -> None:
        with self._lock:
            with self.db.session() as session:
                chunks = read_chunks(session)
            vectors = self.encoder.encode([c.text for c in chunks])
            candidate = FlatIndex(chunks, vectors, self.encoder.signature)
            candidate.persist(self.index_dir)
            try:
                with self.db.session.begin() as session:
                    session.execute(update(Document).values(embedding=self.encoder.signature))
                    register_snapshot(session, candidate)
            except Exception:
                candidate.discard()
                raise
            self._publish(candidate)

    def _ensure_index(self) -> None:
        # Detect a completed legacy import while a development server was idle.
        with self.db.session() as session:
            generation = session.scalar(select(Snapshot.generation))
        current = UUID(self.index.path.stem) if self.index.path else None
        if generation != current:
            self._load_catalog()
        elif self.index.signature != self.encoder.signature:
            self.rebuild()
        elif self.index.index.ntotal != len(self.index.chunks):
            try:
                self.index.restore(self.encoder.signature)
            except (OSError, ValueError, RetrievalError):
                self.rebuild()

    def search(self, query: str, top_k: int, selected: set[UUID], *,
               require_documents: bool = False) -> list[dict]:
        with self._lock, self.db.session() as session:
            names = dict(session.execute(select(Document.id, Document.filename)).all())
            if require_documents and selected.difference(names):
                raise MissingDocumentError("One or more selected documents do not exist.")
            self._ensure_index()
            if not self.index.chunks:
                if require_documents:
                    raise EmptyIndexError("No documents indexed. Upload a text PDF first.")
                return []
            vector = self.encoder.encode([query])
            hits = self.index.search(vector, top_k, selected)
            return [dict(chunk_id=c.id, document_id=c.document_id, filename=names[c.document_id],
                         page_number=c.page_number, text=c.text, score=score)
                    for c, score in hits]
