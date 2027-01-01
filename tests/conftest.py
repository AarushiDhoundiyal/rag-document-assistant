from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from app import documents
from app.main import app


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    monkeypatch.setattr(documents, "documents", {})
    with TestClient(app) as test_client:
        yield test_client
