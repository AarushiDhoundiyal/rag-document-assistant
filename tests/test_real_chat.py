import os

import pytest

from tests.pdf_samples import make_pdf


@pytest.mark.real_model
@pytest.mark.skipif(os.getenv("RUN_REAL_CHAT") != "1", reason="Set RUN_REAL_CHAT=1 for local Ollama")
def test_local_rag(client):
    pdf = make_pdf("Bread dough is made from flour and water.",
                   "The Orion research station has exactly 17 telescopes.")
    upload = client.post("/documents", files={"file": ("station.pdf", pdf, "application/pdf")})
    assert upload.status_code == 201, upload.text
    question = "How many telescopes does the Orion research station have?"
    result = client.post("/chat", json={"question": question})
    print(result.text)
    assert result.status_code == 200
    body = result.json()
    assert "17" in body["answer"]
    assert body["cited_source_ids"] == ["S1"]
    assert body["sources"][0]["page_number"] == 2
    assert body["sources"][0]["document_id"] == upload.json()["id"]
