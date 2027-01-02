import os

import numpy as np
import pytest

from app.main import app
from app.services.chunking import DEFAULT, split_page, token_ids
from tests.pdf_samples import make_pdf


@pytest.mark.real_model
@pytest.mark.skipif(os.getenv("RUN_REAL_MODEL") != "1", reason="Set RUN_REAL_MODEL=1 for MiniLM")
def test_real_retrieval(client):
    import torch

    encoder = app.state.store.encoder
    assert encoder._model is None
    topics = {
        "food.pdf": "Bake a loaf of bread by mixing flour, yeast and water.",
        "os.pdf": "Deadlock requires mutual exclusion, hold and wait, no preemption and circular wait.",
        "space.pdf": "Planets orbit stars because of gravitational attraction.",
    }
    ids = {}
    for name, text in topics.items():
        response = client.post("/documents", files={"file": (name, make_pdf("", text), "application/pdf")})
        assert response.status_code == 201, response.text
        ids[name] = response.json()["id"]
    assert encoder.model.device.type == "cpu"
    assert torch.version.cuda is None
    matrix = app.state.store.index.vectors()
    assert matrix.shape == (3, 384) and matrix.dtype == np.float32
    np.testing.assert_allclose(np.linalg.norm(matrix, axis=1), 1, atol=1e-5)
    for query, name in [("What are the necessary conditions for deadlock?", "os.pdf"),
                        ("How do I make dough?", "food.pdf"), ("Why do worlds circle the sun?", "space.pdf")]:
        result = client.post("/search", json={"query": query}).json()
        hit = result["results"][0]
        print(query, hit["filename"], hit["score"], result["latency_ms"])
        assert hit["document_id"] == ids[name] and hit["page_number"] == 2
    text = "Uncharacteristically complex tokenization " * 140
    end = 0
    for start, stop, count in split_page(text, encoder.tokenizer, DEFAULT):
        assert start <= end < stop
        assert len(token_ids(encoder.tokenizer, text[start:stop])) == count + 2 <= 202
        end = stop
    assert end == len(text)
