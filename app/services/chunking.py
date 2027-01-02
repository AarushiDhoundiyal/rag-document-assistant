import re
from bisect import bisect_right
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Literal, Protocol
from uuid import UUID, uuid4

from app.services.pdf_extractor import ExtractionResult


class Tokenizer(Protocol):
    def __call__(self, text: str, **options) -> dict: ...


@dataclass(frozen=True)
class ChunkConfig:
    size: int = 200
    overlap: int = 30
    max_length: int = 256
    strategy: Literal["sentence", "fixed"] = "sentence"

    def __post_init__(self) -> None:
        if not 0 <= self.overlap < self.size <= self.max_length - 2 or self.max_length > 256:
            raise ValueError("Require 0 <= overlap < size and room for two special tokens.")
        if self.strategy not in ("sentence", "fixed"):
            raise ValueError("Unknown chunk strategy.")


DEFAULT = ChunkConfig()


@dataclass(frozen=True)
class Chunk:
    id: UUID
    document_id: UUID
    page_number: int
    position: int
    start: int
    end: int
    token_count: int
    text: str


def token_ids(tokenizer: Tokenizer, text: str, special: bool = True) -> list[int]:
    return tokenizer(text, add_special_tokens=special, truncation=False,
                     verbose=False)["input_ids"]


def split_page(text: str, tokenizer: Tokenizer, config: ChunkConfig) -> Iterator[tuple[int, int, int]]:
    """Yield half-open character spans and actual standalone token counts."""
    if not text.strip():
        return
    offsets = tokenizer(text, return_offsets_mapping=True, add_special_tokens=False,
                        truncation=False, verbose=False)["offset_mapping"]
    if not offsets:
        raise ValueError("Page has no indexable tokens.")
    # Partition at token starts to retain spaces and ignored Unicode characters.
    starts = [0] + [start for start, _ in offsets[1:]] + [len(text)]
    boundaries = []
    if config.strategy == "sentence":
        for match in re.finditer(r"""[.!?。！？]['"’”)]*(?=\s|$)|\n{2,}""", text):
            boundaries.append(bisect_right(starts, match.end() - 1))
    n = len(offsets)
    left = covered = 0
    while covered < n:
        if config.strategy == "sentence":
            # Reduce overlap if it would split an otherwise complete sentence.
            index = bisect_right(boundaries, covered)
            next_end = boundaries[index] if index < len(boundaries) else n
            if next_end - covered <= config.size:
                left = max(left, next_end - config.size)
        right = min(left + config.size, n)
        if right < n and boundaries:
            index = bisect_right(boundaries, right)
            if index and boundaries[index - 1] > covered:
                right = boundaries[index - 1]
        # WordPiece can tokenize a slice differently at a mid-word boundary.
        while right > covered:
            piece = text[starts[left]:starts[right]]
            count = len(token_ids(tokenizer, piece, False))
            if count and count <= config.size and len(token_ids(tokenizer, piece)) <= config.max_length:
                yield starts[left], starts[right], count
                break
            right -= 1
        else:
            if left < covered:
                left = covered
                continue
            raise ValueError("Cannot split this page within the token budget.")
        covered = right
        left = max(left + 1, right - config.overlap)


def chunk_document(document_id: UUID, result: ExtractionResult, tokenizer: Tokenizer,
                   config: ChunkConfig = DEFAULT) -> list[Chunk]:
    chunks = []
    for page in result.pages:
        text = page.cleaned_text
        for start, end, count in split_page(text, tokenizer, config):
            chunks.append(Chunk(uuid4(), document_id, page.page_number, len(chunks),
                                start, end, count, text[start:end]))
    if not chunks:
        raise ValueError("Document has no indexable text.")
    return chunks
