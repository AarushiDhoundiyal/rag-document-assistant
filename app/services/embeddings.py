import os
from pathlib import Path
from threading import RLock
from uuid import UUID

import numpy as np

from app.services.chunking import DEFAULT, Chunk, chunk_document, token_ids
from app.services.pdf_extractor import ExtractionResult

MODEL = "sentence-transformers/all-MiniLM-L6-v2"
REVISION = "1110a243fdf4706b3f48f1d95db1a4f5529b4d41"
LOCAL_MODEL = Path(__file__).resolve().parents[2] / "models" / REVISION
DIM = 384


class RetrievalError(RuntimeError):
    """A retrieval dependency is unavailable."""


def validate_vectors(vectors: np.ndarray, rows: int) -> None:
    if (vectors.shape != (rows, DIM) or vectors.dtype != np.float32
            or not np.isfinite(vectors).all()
            or not np.allclose(np.linalg.norm(vectors, axis=1), 1, atol=1e-5)):
        raise RetrievalError("Expected finite unit-length float32 MiniLM embeddings.")


class Encoder:
    signature = f"{MODEL}@{REVISION}:{DIM}:float32:l2:{DEFAULT.max_length}"

    def __init__(self, batch_size: int | None = None) -> None:
        self.batch_size = int(os.getenv("EMBED_BATCH_SIZE", "16")) if batch_size is None else batch_size
        if self.batch_size < 1:
            raise ValueError("EMBED_BATCH_SIZE must be positive.")
        self._lock = RLock()
        self._model = None

    @property
    def model(self):
        with self._lock:
            if self._model is None:
                try:
                    import torch
                    from sentence_transformers import SentenceTransformer

                    torch.set_num_threads(min(4, torch.get_num_threads()))
                    model = SentenceTransformer(
                        str(LOCAL_MODEL) if LOCAL_MODEL.is_dir() else MODEL,
                        revision=None if LOCAL_MODEL.is_dir() else REVISION,
                        device="cpu", trust_remote_code=False,
                        model_kwargs={"use_safetensors": True},
                    )
                    if (model.max_seq_length != DEFAULT.max_length or not model.tokenizer.is_fast
                            or model.get_sentence_embedding_dimension() != DIM):
                        raise ValueError("Incompatible tokenizer or model dimensions.")
                    self._model = model
                except Exception as exc:
                    raise RetrievalError(f"Cannot load {MODEL} on CPU. Check model files and dependencies.") from exc
            return self._model

    @property
    def tokenizer(self):
        return self.model.tokenizer

    def prepare(self, document_id: UUID, result: ExtractionResult) -> tuple[list[Chunk], np.ndarray]:
        # Fast tokenizers change padding/truncation settings during batched encode.
        with self._lock:
            chunks = chunk_document(document_id, result, self.tokenizer)
            return chunks, self.encode([chunk.text for chunk in chunks])

    def encode(self, texts: list[str]) -> np.ndarray:
        if not texts:
            return np.empty((0, DIM), dtype=np.float32)
        with self._lock:
            for text in texts:
                ids = token_ids(self.tokenizer, text.strip())
                if len(ids) <= 2 or len(ids) > DEFAULT.max_length:
                    raise ValueError("Expected nonempty text within 256 encoded tokens.")
            try:
                vectors = self.model.encode(texts, batch_size=self.batch_size, device="cpu",
                                            normalize_embeddings=True, convert_to_numpy=True,
                                            show_progress_bar=False)
            except Exception as exc:
                raise RetrievalError("MiniLM inference failed.") from exc
            validate_vectors(vectors, len(texts))
            return vectors
