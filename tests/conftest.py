from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import app


@pytest.fixture(autouse=True)
def upload_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    directory = tmp_path / "uploads"
    monkeypatch.setenv("PDF_UPLOAD_DIR", str(directory))
    return directory


@pytest.fixture
def client(upload_dir: Path) -> Iterator[TestClient]:
    with TestClient(app) as test_client:
        assert app.state.store.directory == upload_dir
        yield test_client


@pytest.fixture(autouse=True)
def offline_model(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> None:
    from tests.fakes import OfflineEncoder

    if request.node.get_closest_marker("real_model") is None:
        monkeypatch.setattr("app.main.Encoder", OfflineEncoder)
