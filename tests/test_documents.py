from datetime import datetime, timedelta
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient


@pytest.fixture
def document(client: TestClient) -> dict[str, object]:
    payload = {"filename": "notes.pdf", "page_count": 1}
    response = client.post("/documents", json=payload)
    assert response.status_code == 201
    return response.json()


def test_create_document(client: TestClient) -> None:
    payload = {"filename": "  Notes.PdF ", "page_count": 2}
    response = client.post("/documents", json=payload)
    assert response.status_code == 201
    assert response.headers["content-type"] == "application/json"
    data = response.json()
    assert set(data) == {"id", "filename", "page_count", "created_at"}
    assert UUID(data["id"]).version == 4
    assert data["filename"] == "Notes.PdF"
    assert type(data["page_count"]) is int
    assert data["page_count"] == 2
    timestamp = datetime.fromisoformat(data["created_at"].replace("Z", "+00:00"))
    assert timestamp.utcoffset() == timedelta(0)


def test_empty_list(client: TestClient) -> None:
    response = client.get("/documents")
    assert response.status_code == 200
    assert response.json() == []


@pytest.mark.parametrize("filename", ["first.pdf", "second.pdf"])
def test_store_is_isolated(client: TestClient, filename: str) -> None:
    assert client.get("/documents").json() == []
    response = client.post("/documents", json={"filename": filename, "page_count": 1})
    assert response.status_code == 201
    assert client.get("/documents").json() == [response.json()]


def test_multiple_documents(client: TestClient, document: dict[str, object]) -> None:
    payload = {"filename": "notes.pdf", "page_count": 1}
    created = client.post("/documents", json=payload)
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


def test_delete_document(client: TestClient, document: dict[str, object]) -> None:
    response = client.delete(f"/documents/{document['id']}")
    assert response.status_code == 204
    assert response.content == b""


def test_deleted_document(client: TestClient, document: dict[str, object]) -> None:
    other = client.post("/documents", json={"filename": "other.pdf", "page_count": 3})
    assert other.status_code == 201
    path = f"/documents/{document['id']}"
    assert client.delete(path).status_code == 204
    assert client.get(path).status_code == 404
    assert client.delete(path).status_code == 404
    assert client.get("/documents").json() == [other.json()]


@pytest.mark.parametrize("method", ["GET", "DELETE"])
def test_missing_document(client: TestClient, method: str) -> None:
    response = client.request(method, f"/documents/{uuid4()}")
    assert response.status_code == 404
    assert response.json() == {"detail": "Document not found"}


@pytest.mark.parametrize("method", ["GET", "DELETE"])
def test_malformed_uuid(client: TestClient, method: str) -> None:
    response = client.request(method, "/documents/bad-id")
    assert response.status_code == 422
    assert response.json()["detail"][0]["loc"] == ["path", "document_id"]


@pytest.mark.parametrize(
    "field, value",
    [
        pytest.param("filename", "", id="empty"),
        pytest.param("filename", "   ", id="whitespace"),
        pytest.param("filename", ".pdf", id="no-stem"),
        pytest.param("filename", "notes.txt", id="wrong-extension"),
        pytest.param("filename", "a.pdf.exe", id="double-extension"),
        pytest.param("filename", 123, id="numeric-filename"),
        pytest.param("filename", None, id="null-filename"),
        pytest.param("page_count", 0, id="zero"),
        pytest.param("page_count", -1, id="negative"),
        pytest.param("page_count", 1.5, id="fraction"),
        pytest.param("page_count", 2.0, id="float"),
        pytest.param("page_count", "2", id="string"),
        pytest.param("page_count", True, id="boolean"),
        pytest.param("page_count", None, id="null-count"),
        pytest.param("id", str(uuid4()), id="client-id"),
        pytest.param("created_at", "2027-01-01T00:00:00Z", id="client-timestamp"),
        pytest.param("author", "reader", id="unknown-field"),
    ],
)
def test_invalid_field(client: TestClient, field: str, value: object) -> None:
    payload = {"filename": "notes.pdf", "page_count": 1, field: value}
    response = client.post("/documents", json=payload)
    assert response.status_code == 422
    assert response.json()["detail"][0]["loc"] == ["body", field]
    assert client.get("/documents").json() == []


@pytest.mark.parametrize("field", ["filename", "page_count"])
def test_missing_field(client: TestClient, field: str) -> None:
    payload = {"filename": "notes.pdf", "page_count": 1}
    del payload[field]
    response = client.post("/documents", json=payload)
    assert response.status_code == 422
    assert response.json()["detail"][0]["loc"] == ["body", field]
    assert client.get("/documents").json() == []
