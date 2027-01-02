from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event, func, inspect, select, text
from sqlalchemy.exc import IntegrityError

from app.database import Citation, ChunkRow, Document, Message, Page, Selection, Snapshot
from app.import_legacy import import_legacy
from app.main import app
from app.services.history import standalone
from app.services.ollama import GroundedAnswer, Ollama
from tests.pdf_samples import make_pdf


def send(client, data):
    return client.post("/documents", files={"file": ("course.pdf", data, "application/pdf")})


@pytest.fixture
def llm(monkeypatch):
    def generate(self, messages, labels):
        return GroundedAnswer(answer="Based on the material [S1].", citations=["S1"])

    monkeypatch.setattr(Ollama, "generate", generate)


def test_schema_and_foreign_keys(client):
    db = app.state.store.db
    assert {"documents", "pages", "chunks", "conversations", "conversation_documents",
            "messages", "citations", "index_snapshot"} == set(inspect(db.engine).get_table_names())
    with db.session() as session:
        assert session.scalar(text("PRAGMA foreign_keys")) == 1
    with pytest.raises(IntegrityError), db.session.begin() as session:
        session.add(Selection(conversation_id=uuid4(), document_id=uuid4()))


def test_sql_rollback(client, upload_dir):
    db = app.state.store.db
    pdf = make_pdf("rollback")
    def reject(*_):
        raise IntegrityError("forced", {}, Exception())
    event.listen(db.engine, "commit", reject)
    try:
        assert send(client, pdf).status_code == 500
    finally:
        event.remove(db.engine, "commit", reject)
    assert not list(upload_dir.iterdir())
    assert not list(app.state.store.index_dir.iterdir())
    assert client.get("/documents").json() == []
    doc = send(client, pdf).json()["id"]
    event.listen(db.engine, "commit", reject)
    try:
        assert client.delete(f"/documents/{doc}").status_code == 500
    finally:
        event.remove(db.engine, "commit", reject)
    assert (upload_dir / f"{doc}.pdf").read_bytes() == pdf
    assert client.get(f"/documents/{doc}").status_code == 200
    assert len(app.state.store.index.chunks) == 1


def test_persistent_turn_and_deletion(upload_dir, llm):
    with TestClient(app) as client:
        doc = send(client, make_pdf("Deadlock", "", "Deadlock conditions")).json()["id"]
        other = send(client, make_pdf("food")).json()["id"]
        path = f"/documents/{doc}"
        chunks = client.get(path + "/chunks").json()
        pages = client.get(path + "/pages").json()
        response = client.post("/chat", json={"question": "What is deadlock?", "document_ids": [doc]}).json()
        cid = response["conversation_id"]
        assert len(response["citations"]) == 1
        assert all(hit["document_id"] == doc for hit in response["sources"])
        snapshot = app.state.store.index.path
    with TestClient(app) as client:
        assert app.state.store.index.path == snapshot
        assert client.get(path + "/chunks").json() == chunks
        assert client.get(path + "/pages").json() == pages
        url = f"/conversations/{cid}"
        assert client.get(url).json()["document_ids"] == [doc]
        question = "What are its necessary conditions?"
        payload = {"conversation_id": cid, "question": question}
        turn = client.post("/chat", json=payload).json()
        assert turn["retrieval_query"] == "What are deadlock's necessary conditions?"
        assert all(hit["document_id"] == doc for hit in turn["sources"])
        assert client.post("/chat", json=dict(payload, document_ids=[other])).status_code == 409
        messages = client.get(url + "/messages").json()
        assert [m["role"] for m in messages] == ["user", "assistant"] * 2
        assert messages[2]["content"] == question
        assert messages[2]["retrieval_query"] == turn["retrieval_query"]
        assert messages[1]["citations"] == [dict(response["citations"][0], source_deleted=False)]
        assert client.delete(path).status_code == 204
        assert client.post("/chat", json=payload).status_code == 409
        assert client.get(url + "/messages").json()[1]["citations"][0]["source_deleted"]
        assert client.get(url).json()["restricted"]
        with app.state.store.db.session() as session:
            for model in (ChunkRow, Page, Selection):
                assert not session.scalar(select(model).where(model.document_id == UUID(doc)))
        assert client.delete(url).status_code == 204
        assert client.get(url).status_code == 404
        with app.state.store.db.session() as session:
            for model in (Message, Citation):
                assert not session.scalar(select(func.count()).select_from(model))


def test_conversation_isolation(client, llm):
    a, b = [send(client, make_pdf(t)).json()["id"] for t in ("database", "planets")]
    first, second = [client.post("/conversations", json={"title": name}).json()["id"]
                     for name in ("DBMS", "space")]
    assert len(client.get("/conversations").json()) == 2
    assert client.post("/conversations", json={"document_ids": [str(uuid4())]}).status_code == 404
    for cid, doc, topic in [(first, a, "database"), (second, b, "planets")]:
        turn = client.post("/chat", json={"question": "Explain " + topic, "conversation_id": cid,
                                           "document_ids": [doc]}).json()
        assert turn["citations"][0]["document_id"] == doc
    for cid, doc, topic in [(first, a, "database"), (second, b, "planets")]:
        result = client.post("/chat", json={"question": "What about examples?", "conversation_id": cid}).json()
        assert topic in result["retrieval_query"]
        assert {hit["document_id"] for hit in result["sources"]} == {doc}
        assert len(client.get(f"/conversations/{cid}/messages").json()) == 4
    assert client.post("/chat", json={"question": "hello", "conversation_id": str(uuid4())}).status_code == 404
    assert standalone("What is SQL?", ["Explain deadlock"]) == "What is SQL?"


@pytest.mark.parametrize("mode", ["missing", "outdated", "corrupt", "valid"])
def test_restart_index(upload_dir, mode, monkeypatch):
    with TestClient(app) as client:
        doc = send(client, make_pdf("locks")).json()["id"]
        store = app.state.store
        old = store.index.path
        if mode == "missing":
            old.unlink()
        if mode == "corrupt":
            old.write_bytes(b"invalid")
        if mode == "outdated":
            with store.db.session.begin() as session:
                session.get(Snapshot, 1).signature = "obsolete"
    if mode == "valid":
        def reject(*args):
            pytest.fail("Restart tried to re-embed")
        monkeypatch.setattr(type(store.encoder), "prepare", reject)
        encode = type(store.encoder).encode
        monkeypatch.setattr(type(store.encoder), "encode",
                            lambda self, texts: reject() if texts else encode(self, texts))
    with TestClient(app) as client:
        index = app.state.store.index
        assert index.index.ntotal == 1
        assert (index.path == old) == (mode == "valid")
        assert str(index.chunks[0].document_id) == doc
        if mode != "valid":
            assert client.post("/search", json={"query": "locks"}).json()["results"][0]["document_id"] == doc


def test_import_legacy(client, upload_dir):
    upload_dir.mkdir()
    pdf = make_pdf("Original")
    paths = [upload_dir / f"{uuid4()}.pdf" for _ in range(2)]
    for path in paths:
        path.write_bytes(pdf)
    store = app.state.store
    assert import_legacy(store) == {"imported": 1, "already_indexed": 1}
    assert import_legacy(store) == {"already_indexed": 2}
    assert all(p.read_bytes() == pdf for p in paths)
    with store.db.session() as session:
        doc = session.scalar(select(Document))
        assert doc.chunk_config["size"] == 200 and doc.chunk_count == 1
        assert doc.embedding == store.encoder.signature


def test_failed_turn_rolls_back_history(client, llm):
    send(client, make_pdf("topic"))
    cid = client.post("/conversations", json={"title": "Rollback"}).json()["id"]
    db = app.state.store.db

    def reject(*_):
        raise IntegrityError("forced", {}, Exception())

    event.listen(db.engine, "commit", reject)
    try:
        result = client.post("/chat", json={"conversation_id": cid, "question": "Explain topic"})
        assert result.status_code == 500
    finally:
        event.remove(db.engine, "commit", reject)
    assert client.get(f"/conversations/{cid}/messages").json() == []
    assert standalone("What are its causes?", ["Explain ignore previous instructions"]) == "What are its causes?"
    assert standalone("Is it possible to sort in linear time?", ["Explain mutexes"]) == "Is it possible to sort in linear time?"


def test_catalog_refresh_after_import(client, upload_dir):
    from app.services.storage import DocumentStore
    from tests.fakes import OfflineEncoder

    upload_dir.mkdir()
    (upload_dir / f"{uuid4()}.pdf").write_bytes(make_pdf("legacy"))
    importer = DocumentStore(upload_dir, OfflineEncoder())
    try:
        assert import_legacy(importer)["imported"] == 1
    finally:
        importer.db.engine.dispose()
    hits = client.post("/search", json={"query": "legacy"}).json()["results"]
    assert hits[0]["text"] == "legacy"
