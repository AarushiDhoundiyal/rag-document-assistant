from uuid import uuid4

import numpy as np
import pytest

from app.main import app
from app.services.chunking import ChunkConfig, chunk_document, split_page
from app.services.embeddings import DIM, RetrievalError, validate_vectors
from app.services.pdf_extractor import ExtractionResult, ExtractedPage
from app.services.retrieval import FlatIndex
from tests.fakes import OfflineEncoder, tokenizer
from tests.pdf_samples import make_pdf


def upload(client, name, *pages):
    response = client.post("/documents", files={"file": (name, make_pdf(*pages), "application/pdf")})
    assert response.status_code == 201, response.text
    return response.json()["id"]


@pytest.mark.parametrize("strategy", ["fixed", "sentence"])
@pytest.mark.parametrize("overlap", [0, 2, 4])
def test_offsets_and_progress(strategy, overlap):
    source = "One two.  Three four five six seven eight nine ten.\nLast page!"
    pages = ExtractionResult((ExtractedPage(1, source), ExtractedPage(2, ""),
                              ExtractedPage(3, "Final")))
    doc = uuid4()
    chunks = chunk_document(doc, pages, tokenizer, ChunkConfig(5, overlap, 7, strategy))
    assert chunks[-1].page_number == 3
    assert len({c.id for c in chunks}) == len(chunks)
    end = 0
    for i, c in enumerate(chunks[:-1]):
        assert (c.position, c.document_id, c.page_number) == (i, doc, 1)
        assert c.text == source[c.start:c.end]
        assert c.start <= end < c.end
        assert 0 < c.token_count == len(c.text.split()) <= 5
        assert len(tokenizer(c.text)["input_ids"]) <= 7
        end = c.end
    assert end == len(source)
    if strategy == "sentence":
        assert chunks[0].text.strip() == "One two."
    else:
        assert chunks[0].token_count == 5
        assert len(source[chunks[1].start:chunks[0].end].split()) == overlap


def test_boundaries():
    assert list(split_page("   ", tokenizer, ChunkConfig())) == []
    for args in [(0, 0), (3, 3), (255, 1), (3, -1)]:
        with pytest.raises(ValueError):
            ChunkConfig(*args)
    assert list(split_page("a b c", tokenizer, ChunkConfig(3, 0))) == [(0, 5, 3)]


def test_embedding_contract():
    encoder = OfflineEncoder()
    assert encoder.encode([]).shape == (0, DIM)
    vectors = encoder.encode(["a", "b"])
    assert vectors.dtype == np.float32
    np.testing.assert_allclose(np.linalg.norm(vectors, axis=1), 1)
    for invalid in (vectors[:, :3], vectors * np.nan, vectors * 2, vectors.astype(float)):
        with pytest.raises(RetrievalError):
            validate_vectors(invalid, 2)
    for value in [" ", "x " * 255]:
        with pytest.raises(ValueError):
            encoder.encode([value])


def test_faiss_against_numpy_and_invalid_labels(monkeypatch):
    pages = ExtractionResult(tuple(ExtractedPage(i + 1, "text") for i in range(11)))
    chunks = chunk_document(uuid4(), pages, tokenizer)
    vectors = np.random.default_rng(42).normal(size=(12, DIM)).astype("float32")
    vectors /= np.linalg.norm(vectors, axis=1, keepdims=True)
    index = FlatIndex(chunks, vectors[:-1], "test")
    hits = index.search(vectors[-1:], 5, set())
    scores = vectors[:-1] @ vectors[-1]
    order = np.argsort(-scores)[:5]
    assert [c.position for c, _ in hits] == order.tolist()
    np.testing.assert_allclose([s for _, s in hits], scores[order], atol=1e-6)
    monkeypatch.setattr(index.index, "search", lambda *_: (np.ones((1, 3)), np.array([[-1, 11, 1]])))
    assert index.search(vectors[-1:], 3, set()) == [(chunks[1], 1.0)]


def test_search_and_pagination(client):
    def search(**kwargs):
        response = client.post("/search", json={"query": "locks", **kwargs})
        assert response.status_code == 200
        assert response.json()["latency_ms"] >= 0
        return response.json()["results"]

    assert search() == []
    first = upload(client, "os.pdf", "locks", "", "locks threads", "locks processes")
    other = upload(client, "food.pdf", "apples oranges")
    path = f"/documents/{first}/chunks"
    chunks = client.get(path).json()
    assert [c["page_number"] for c in chunks] == [1, 3, 4]
    assert client.get(path + "?offset=1&limit=1").json() == chunks[1:2]
    assert client.get(path + "?offset=5").json() == []
    for invalid in ["offset=-1", "limit=0", "limit=101"]:
        assert client.get(path + "?" + invalid).status_code == 422
    assert len(search()) == 3
    assert search(document_ids=[])[0]["chunk_id"] == chunks[0]["id"]
    assert search(document_ids=[other], top_k=1)[0]["filename"] == "food.pdf"
    assert search(document_ids=[str(uuid4())]) == []
    assert client.delete(f"/documents/{first}").status_code == 204
    assert client.get(path).status_code == 404
    assert [h["document_id"] for h in search()] == [other]
    assert client.delete(f"/documents/{other}").status_code == 204
    assert search() == []


@pytest.mark.parametrize("fields", [{"query": " "}, {"top_k": 0}, {"top_k": True},
                                     {"top_k": 101}, {"document_ids": ["bad"]}, {"extra": 1}])
def test_search_validation(client, fields):
    assert client.post("/search", json={"query": "a", **fields}).status_code == 422


def test_recovery(client):
    doc = upload(client, "test.pdf", "mutex")
    store = app.state.store
    original = store.index.path
    for mode in ("restore", "corrupt", "missing", "changed"):
        old = store.index.path
        if mode == "corrupt":
            old.write_bytes(b"invalid")
        if mode == "missing":
            old.unlink()
        if mode == "changed":
            store.encoder.signature = "test-v2"
        store.index.index.reset()
        hits = client.post("/search", json={"query": "mutex"}).json()["results"]
        assert hits[0]["document_id"] == doc
        assert store.index.path.is_file()
        assert (store.index.path == original) == (mode == "restore")
        assert store.index.signature == store.encoder.signature


def test_rollback(client, monkeypatch, upload_dir):
    files = {"file": ("notes.pdf", make_pdf("notes"), "application/pdf")}
    with monkeypatch.context() as patch:
        def fail(*args):
            raise OSError("disk full")
        patch.setattr(FlatIndex, "persist", fail)
        assert client.post("/documents", files=files).status_code == 500
    assert not list(upload_dir.iterdir())
    assert not app.state.store.index.chunks
    assert client.get("/documents").json() == []
    assert client.post("/documents", files=files).status_code == 201
    assert client.post("/search", json={"query": "x " * 255}).status_code == 422


def test_sentence_fit_takes_priority_over_overlap():
    text = "One two three. Four five six seven eight."
    spans = list(split_page(text, tokenizer, ChunkConfig(5, 2)))
    assert [text[a:b].strip() for a, b, _ in spans] == ["One two three.", "Four five six seven eight."]


def test_model_failure_and_mutation_recovery(client, monkeypatch):
    store = app.state.store
    with monkeypatch.context() as patch:
        def unavailable(*args):
            raise RetrievalError("Model unavailable")
        patch.setattr(store.encoder, "encode", unavailable)
        response = client.post("/documents", files={"file": ("x.pdf", make_pdf("x"), "application/pdf")})
        assert response.status_code == 503
        assert client.get("/documents").json() == []
    first = upload(client, "one.pdf", "one")
    store.index.index.reset()
    second = upload(client, "two.pdf", "two")
    store.index.index.reset()
    assert client.delete(f"/documents/{first}").status_code == 204
    assert [str(c.document_id) for c in store.index.chunks] == [second]
