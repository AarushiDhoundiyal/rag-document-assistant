import hashlib
import json
import logging
from pathlib import Path
from uuid import UUID, uuid4

import faiss
import numpy as np

from app.services.chunking import Chunk
from app.services.embeddings import DIM, Encoder, RetrievalError, validate_vectors


class FlatIndex:
    """One immutable generation. The document store swaps generations under its lock."""

    def __init__(self, chunks: list[Chunk], vectors: np.ndarray, signature: str):
        validate_vectors(vectors, len(chunks))
        self.chunks = chunks
        self.signature = signature
        self.index = faiss.IndexFlatIP(DIM)
        if chunks:
            self.index.add(np.ascontiguousarray(vectors))
        self.path: Path | None = None
        self.checksum = ""

    def vectors(self) -> np.ndarray:
        return self.index.reconstruct_n(0, len(self.chunks))

    def search(self, query: np.ndarray, top_k: int, selected: set[UUID]):
        validate_vectors(query, 1)
        if not self.chunks:
            return []
        # Exact search over all rows for a filtered request, then truncate eligible hits.
        k = len(self.chunks) if selected else min(top_k, len(self.chunks))
        scores, rows = self.index.search(query, k)
        matches = []
        for score, row in zip(scores[0], rows[0]):
            if not 0 <= row < len(self.chunks):
                continue
            chunk = self.chunks[row]
            if not selected or chunk.document_id in selected:
                matches.append((chunk, float(score)))
                if len(matches) == top_k:
                    break
        return matches

    def header(self) -> bytes:
        rows = [(str(c.id), hashlib.sha256(c.text.encode()).hexdigest()) for c in self.chunks]
        return json.dumps([self.signature, rows]).encode() + b"\n"

    def persist(self, directory: Path) -> None:
        if not self.chunks:
            return
        directory.mkdir(parents=True, exist_ok=True)
        path = directory / f"{uuid4()}.flat"
        data = self.header() + self.vectors().astype("<f4", copy=False).tobytes()
        handle = path.open("xb")
        try:
            with handle:
                if handle.write(data) != len(data):
                    raise OSError("Incomplete index snapshot")
        except Exception:
            path.unlink(missing_ok=True)
            raise
        self.path = path
        self.checksum = hashlib.sha256(data).hexdigest()

    @classmethod
    def load(cls, chunks: list[Chunk], signature: str, path: Path, checksum: str) -> "FlatIndex":
        candidate = cls([], np.empty((0, DIM), dtype=np.float32), signature)
        candidate.chunks = chunks
        candidate.path = path
        candidate.checksum = checksum
        candidate.restore(signature)
        return candidate

    def restore(self, signature: str) -> None:
        # Trust only the SQL catalog's digest and ordered IDs. Never deserialize FAISS files.
        if signature != self.signature or self.path is None:
            raise ValueError("Missing or incompatible snapshot.")
        header = self.header()
        size = len(header) + len(self.chunks) * DIM * 4
        with self.path.open("rb") as stream:
            data = stream.read(size + 1)
        if (len(data) != size or not data.startswith(header)
                or hashlib.sha256(data).hexdigest() != self.checksum):
            raise ValueError("Invalid index snapshot.")
        vectors = np.frombuffer(data, dtype="<f4", offset=len(header)).reshape(-1, DIM)
        validate_vectors(vectors, len(self.chunks))
        restored = faiss.IndexFlatIP(DIM)
        restored.add(vectors)
        self.index = restored

    def discard(self) -> None:
        if self.path is not None:
            try:
                self.path.unlink(missing_ok=True)
            except OSError:
                logging.exception("Failed to remove obsolete index snapshot")

    def updated(self, encoder: Encoder, additions: list[Chunk], vectors: np.ndarray,
                remove: UUID | None = None) -> "FlatIndex":
        if encoder.signature != self.signature:
            raise RetrievalError("Embedding configuration changed. Rebuild the index.")
        keep = [i for i, c in enumerate(self.chunks) if c.document_id != remove]
        chunks = [self.chunks[i] for i in keep] + additions
        combined = np.concatenate((self.vectors()[keep], vectors))
        return FlatIndex(chunks, combined, encoder.signature)
