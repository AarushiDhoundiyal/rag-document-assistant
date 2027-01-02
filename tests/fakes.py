import re
from zlib import crc32

import numpy as np

from app.services.embeddings import DIM, Encoder


def tokenizer(text: str, add_special_tokens: bool = True, **kwargs) -> dict:
    spans = [match.span() for match in re.finditer(r"\S+", text)]
    return {"offset_mapping": spans, "input_ids": [1] * (len(spans) + 2 * add_special_tokens)}


class FakeModel:
    tokenizer = staticmethod(tokenizer)

    def encode(self, texts: list[str], **kwargs) -> np.ndarray:
        matrix = np.zeros((len(texts), DIM), dtype=np.float32)
        for row, text in enumerate(texts):
            for word in text.lower().split():
                matrix[row, crc32(word.encode()) % DIM] += 1
        return matrix / np.linalg.norm(matrix, axis=1, keepdims=True)


class OfflineEncoder(Encoder):
    signature = "test-v1"

    def __init__(self) -> None:
        super().__init__()
        self._model = FakeModel()
