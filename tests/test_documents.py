from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from datetime import datetime, timedelta
from uuid import UUID, uuid4

import pymupdf
import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.services import upload
from tests.pdf_samples import make_pdf


def pdf_file(data: bytes, name: str = "notes.pdf") -> dict[str, tuple[str, bytes, str]]:
    return {"file": (name, data, "application/pdf")}


@pytest.fixture
def document(client: TestClient) -> dict[str, object]:
    response = client.post("/documents", files=pdf_file(make_pdf("Notes")))
    assert response.status_code == 201
    return response.json()


def test_create_document(client: TestClient) -> None:
    pdf = make_pdf("Café", "", "DBMS")
    response = client.post("/documents", files=pdf_file(pdf, " Notes.PdF "))
    assert response.status_code == 201
    assert response.headers["content-type"] == "application/json"
    data = response.json()
    assert set(data) == {
        "id", "filename", "page_count", "file_size_bytes",
        "total_character_count", "created_at", "status",
    }
    assert UUID(data["id"]).version == 4
    assert data["filename"] == "Notes.PdF"
    assert data["file_size_bytes"] == len(pdf)
    assert data["page_count"] == 3
    assert data["total_character_count"] == 10
    assert data["status"] == "processed"
    timestamp = datetime.fromisoformat(data["created_at"].replace("Z", "+00:00"))
    assert timestamp.utcoffset() == timedelta(0)
    pages = client.get(f"/documents/{data['id']}/pages")
    assert pages.status_code == 200
    assert pages.json() == [
        {"page_number": 1, "text": "Café"},
        {"page_number": 2, "text": ""},
        {"page_number": 3, "text": "DBMS"},
    ]


def test_empty_list(client: TestClient) -> None:
    response = client.get("/documents")
    assert response.status_code == 200
    assert response.json() == []


@pytest.mark.parametrize("filename", ["first.pdf", "second.pdf"])
def test_store_is_isolated(client: TestClient, filename: str) -> None:
    assert client.get("/documents").json() == []
    response = client.post("/documents", files=pdf_file(make_pdf("One"), filename))
    assert response.status_code == 201
    assert client.get("/documents").json() == [response.json()]


def test_multiple_documents(client: TestClient, document: dict[str, object]) -> None:
    created = client.post("/documents", files=pdf_file(make_pdf("Other")))
    assert created.status_code == 201
    second = created.json()
    assert second["id"] != document["id"]
    response = client.get("/documents")
    assert response.status_code == 200
    assert response.json() == [document, second]


def test_get_document(client: TestClient, document: dict[str, object]) -> None:
    response = client.get(f"/documents/{document['id']}")
    assert response.status_code == 200
    assert response.json() == document


def test_deleted_document(client: TestClient, document: dict[str, object]) -> None:
    other = client.post("/documents", files=pdf_file(make_pdf("Other")))
    assert other.status_code == 201
    path = f"/documents/{document['id']}"
    deleted = client.delete(path)
    assert deleted.status_code == 204
    assert deleted.content == b""
    assert client.get(path).status_code == 404
    assert client.get(path + "/pages").status_code == 404
    assert client.delete(path).status_code == 404
    assert client.get("/documents").json() == [other.json()]


@pytest.mark.parametrize("method, suffix", [("GET", ""), ("GET", "/pages"), ("DELETE", "")])
def test_missing_and_malformed_ids(client: TestClient, method: str, suffix: str) -> None:
    response = client.request(method, f"/documents/{uuid4()}{suffix}")
    assert response.status_code == 404
    assert response.json() == {"detail": "Document not found"}
    response = client.request(method, f"/documents/bad-id{suffix}")
    assert response.status_code == 422
    assert response.json()["detail"][0]["loc"] == ["path", "document_id"]


def test_missing_or_extra_fields(client: TestClient) -> None:
    assert client.post("/documents").status_code == 422
    old = {"filename": "a.pdf", "page_count": 3}
    assert client.post("/documents", json=old).status_code == 422
    pdf = pdf_file(make_pdf("hello"))
    assert client.post("/documents", files=pdf, data={"page_count": "5"}).status_code == 422
    repeated = [("file", pdf["file"])] * 2
    assert client.post("/documents", files=repeated).status_code == 422
    assert client.get("/documents").json() == []


@pytest.mark.parametrize(
    "name, media_type, expected",
    [
        ("", "application/pdf", 422),
        ("   ", "application/pdf", 422),
        (".pdf", "application/pdf", 422),
        ("notes.txt", "application/pdf", 415),
        ("a.pdf.exe", "application/pdf", 415),
        ("a.pdf", "image/png", 415),
        ("a.pdf", "application/octet-stream", 415),
    ],
)
def test_file_headers(client: TestClient, name: str, media_type: str, expected: int) -> None:
    files = {"file": (name, make_pdf("Hi"), media_type)}
    assert client.post("/documents", files=files).status_code == expected
    assert client.get("/documents").json() == []


def test_invalid_content(client: TestClient) -> None:
    pdf = make_pdf("Notes")
    image = pymupdf.Pixmap(pymupdf.csRGB, (0, 0, 8, 8), False)
    image.clear_with(255)
    for data in (b"", b"fake", image.tobytes("png"), pdf[:80], pdf[:pdf.index(b"xref")]):
        response = client.post("/documents", files=pdf_file(data))
        assert response.status_code == 400, response.text
    assert client.get("/documents").json() == []


def test_unsupported_documents(client: TestClient) -> None:
    with pymupdf.open() as doc:
        doc.new_page().insert_text((72, 72), "Restricted")
        restricted = doc.tobytes(encryption=pymupdf.PDF_ENCRYPT_AES_256, owner_pw="test")
    for data in (make_pdf("", ""), make_pdf("Secret", encrypted=True), restricted):
        response = client.post("/documents", files=pdf_file(data))
        assert response.status_code == 422
    assert client.get("/documents").json() == []


def test_actual_size_limit(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    pdf = make_pdf("OK")
    monkeypatch.setattr(upload, "MAX_PDF_BYTES", len(pdf))
    too_big = client.post("/documents", files=pdf_file(pdf + b" "))
    assert too_big.status_code == 413
    assert client.get("/documents").json() == []
    assert client.post("/documents", files=pdf_file(pdf)).status_code == 201


def test_page_limit(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(upload, "MAX_PDF_PAGES", 2)
    over = client.post("/documents", files=pdf_file(make_pdf("", "", "")))
    assert over.status_code == 422
    assert "2 pages" in over.json()["detail"]
    assert client.get("/documents").json() == []
    assert client.post("/documents", files=pdf_file(make_pdf("OK", ""))).status_code == 201


def test_upload_schema(client: TestClient) -> None:
    schema = client.get("/openapi.json").json()
    content = schema["paths"]["/documents"]["post"]["requestBody"]["content"]
    ref = content["multipart/form-data"]["schema"]["$ref"]
    body = schema["components"]["schemas"][ref.split("/")[-1]]
    assert body["required"] == ["file"]
    assert body["properties"]["file"]["format"] == "binary"
    assert body["properties"]["file"]["contentMediaType"] == "application/pdf"


def test_spooled_upload(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    from starlette.formparsers import MultiPartParser

    monkeypatch.setattr(MultiPartParser, "spool_max_size", 128)
    with pymupdf.open() as doc:
        doc.new_page().insert_text((72, 72), "Notes")
        pdf = doc.tobytes()
    response = client.post("/documents", files=pdf_file(pdf))
    assert response.status_code == 201
    assert response.json()["file_size_bytes"] == len(pdf)


def test_safe_storage(client: TestClient, upload_dir: Path) -> None:
    data = make_pdf("Original")
    name = "../unusual report (1).pdf"
    response = client.post("/documents", files=pdf_file(data, name))
    assert response.status_code == 201
    assert response.json()["filename"] == name
    path = upload_dir / f"{response.json()['id']}.pdf"
    assert list(upload_dir.iterdir()) == [path]
    assert path.read_bytes() == data
    assert not (upload_dir / name).exists()


@pytest.mark.parametrize("name", ["notes.pdf", "renamed.pdf"])
def test_duplicate(client: TestClient, upload_dir: Path, name: str) -> None:
    data = make_pdf("One")
    first = client.post("/documents", files=pdf_file(data))
    assert first.status_code == 201
    assert client.post("/documents", files=pdf_file(data, name)).status_code == 409
    assert client.get("/documents").json() == [first.json()]
    assert len(list(upload_dir.iterdir())) == 1


def test_concurrent_duplicates(client: TestClient, upload_dir: Path) -> None:
    data = make_pdf("Concurrent")
    with ThreadPoolExecutor(max_workers=2) as pool:
        requests = [pool.submit(client.post, "/documents", files=pdf_file(data)) for _ in range(2)]
        assert sorted(task.result().status_code for task in requests) == [201, 409]
    assert len(list(upload_dir.iterdir())) == 1


def test_same_name_different_bytes(client: TestClient, upload_dir: Path) -> None:
    for text in ("First", "Second"):
        data = make_pdf(text)
        response = client.post("/documents", files=pdf_file(data))
        assert response.status_code == 201
        assert (upload_dir / f"{response.json()['id']}.pdf").read_bytes() == data
    assert len(list(upload_dir.iterdir())) == 2


@pytest.mark.parametrize("already_missing", [False, True])
def test_remove_and_reupload(client: TestClient, upload_dir: Path, already_missing: bool) -> None:
    data = make_pdf("Delete")
    record = client.post("/documents", files=pdf_file(data)).json()
    path = upload_dir / f"{record['id']}.pdf"
    assert path.exists()
    if already_missing:
        path.unlink()
    url = f"/documents/{record['id']}"
    assert client.delete(url).status_code == 204
    assert not path.exists()
    assert client.get(url + "/pages").status_code == 404
    assert client.get("/documents").json() == []
    again = client.post("/documents", files=pdf_file(data))
    assert again.status_code == 201
    assert again.json()["id"] != record["id"]


def test_rejected_pdf_leaves_no_file(client: TestClient, upload_dir: Path) -> None:
    for _ in range(2):
        assert client.post("/documents", files=pdf_file(b"bad")).status_code == 400
    assert not upload_dir.exists()
    assert client.get("/documents").json() == []


def test_partial_write(client: TestClient, upload_dir: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from unittest.mock import MagicMock

    data = make_pdf("Retry")
    original_open = Path.open

    def simulate_full_disk(path: Path, mode: str):
        handle = original_open(path, mode)
        if path.parent != upload_dir:
            return handle
        handle.write(data[:5])
        wrapped = MagicMock(wraps=handle)
        wrapped.write.side_effect = OSError("Disk full")
        wrapped.__exit__.side_effect = handle.__exit__
        return wrapped

    with monkeypatch.context() as patch:
        patch.setattr(Path, "open", simulate_full_disk)
        assert client.post("/documents", files=pdf_file(data)).status_code == 500
    assert list(upload_dir.iterdir()) == []
    assert client.get("/documents").json() == []
    assert client.post("/documents", files=pdf_file(data)).status_code == 201


def test_failed_delete_keeps_record(client: TestClient, upload_dir: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from unittest.mock import Mock

    data = make_pdf("Keep")
    record = client.post("/documents", files=pdf_file(data)).json()
    url = f"/documents/{record['id']}"
    with monkeypatch.context() as patch:
        patch.setattr(Path, "unlink", Mock(side_effect=PermissionError()))
        assert client.delete(url).status_code == 500
    assert (upload_dir / f"{record['id']}.pdf").read_bytes() == data
    assert client.get(url).json() == record
    assert client.post("/documents", files=pdf_file(data)).status_code == 409
    assert client.delete(url).status_code == 204


def test_restart_retains_files_and_metadata(upload_dir: Path) -> None:
    data = make_pdf("Persist")
    with TestClient(app) as first:
        assert app.state.store.directory == upload_dir
        record = first.post("/documents", files=pdf_file(data)).json()
    with TestClient(app) as second:
        assert app.state.store.directory == upload_dir
        assert second.get("/documents").json() == [record]
        assert second.get(f"/documents/{record['id']}").json() == record
        assert second.post("/documents", files=pdf_file(data)).status_code == 409
    assert (upload_dir / f"{record['id']}.pdf").read_bytes() == data
    assert len(list(upload_dir.iterdir())) == 1
