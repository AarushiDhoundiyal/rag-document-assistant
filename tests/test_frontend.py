from contextlib import nullcontext

import httpx
import pytest
from streamlit.testing.v1 import AppTest

from app.services.ollama import GroundedAnswer, Ollama
from frontend.api_client import API, APIError
from tests.pdf_samples import make_pdf


@pytest.fixture
def ui_api(client, monkeypatch):
    def generate(self, messages, labels):
        return GroundedAnswer(answer="A supported answer [S1].", citations=["S1"])

    monkeypatch.setattr(Ollama, "generate", generate)
    monkeypatch.setattr("frontend.api_client.connect", lambda: nullcontext(client))
    return API(client)


def test_frontend_backend_contract(ui_api):
    api = ui_api
    assert api.library() == ([], [])
    pdf = make_pdf("Topic", "More notes")
    doc = api.upload("notes.pdf", pdf)
    with pytest.raises(APIError) as duplicate:
        api.upload("other.pdf", pdf)
    assert duplicate.value.status == 409
    answer = api.ask("What is a topic?", None, [doc["id"]])
    cid = answer["conversation_id"]
    assert answer["retrieved_chunk_count"] == 2
    assert answer["model_name"]
    assert answer["citations"][0]["filename"] == "notes.pdf"
    assert api.messages(cid)[1]["id"] == answer["assistant_message_id"]
    api.ask("What about examples?", cid, [doc["id"]])
    assert len(api.messages(cid)) == 4
    api.delete("documents", doc["id"])
    assert api.messages(cid)[1]["citations"][0]["source_deleted"]
    api.delete("conversations", cid)
    assert api.library() == ([], [])


@pytest.mark.parametrize("failure,expected", [
    (httpx.ConnectError("private path"), "Cannot reach"),
    (httpx.ReadTimeout("private path"), "timed out"),
    (httpx.Response(503, json={"detail": "Cannot reach Ollama"}), "Ollama"),
    (httpx.Response(502, text="private path"), "invalid answer"),
    (httpx.Response(200, text="private path"), "Unexpected"),
])
def test_api_errors(failure, expected):
    def handler(request):
        if isinstance(failure, Exception):
            raise failure
        return failure
    with httpx.Client(base_url="http://test", transport=httpx.MockTransport(handler)) as http:
        with pytest.raises(APIError, match=expected) as exc:
            API(http).ask("Why?", None, [])
        assert "private path" not in str(exc.value)


def test_streamlit_chat_reruns_and_delete(ui_api):
    doc = ui_api.upload("study.pdf", make_pdf("Topic"))
    ui = AppTest.from_file("frontend/app.py", default_timeout=20).run()
    assert not ui.exception
    assert ui.checkbox[0].value
    ui.chat_input[0].set_value("Explain topic").run()
    assert not ui.exception and len(ui.chat_message) == 2
    cid = ui_api.library()[1][0]["id"]
    assert any("study.pdf" in panel.label for panel in [*ui.expander, *ui.status])
    ui.toggle[0].set_value(True).run()
    assert any(panel.label == "Retrieval details" for panel in [*ui.expander, *ui.status])
    assert len(ui_api.messages(cid)) == 2
    ui.chat_input[0].set_value("What about examples?").run()
    assert len(ui.chat_message) == 4
    next(b for b in ui.button if b.label == "New conversation").click().run()
    assert not ui.chat_message
    ui.button(key="chat-" + cid).click().run()
    assert len(ui.chat_message) == 4
    ui.button(key="remove-" + doc["id"]).click().run()
    next(b for b in ui.button if b.label == "Cancel").click().run()
    assert len(ui_api.library()[0]) == 1
    ui.button(key="remove-" + doc["id"]).click().run()
    next(b for b in ui.button if b.label == "Delete").click().run()
    assert not ui.exception and ui.chat_input[0].disabled
    ui.button(key="remove-" + cid).click().run()
    next(b for b in ui.button if b.label == "Delete").click().run()
    assert ui_api.library() == ([], [])
