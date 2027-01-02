"""HTTP-only boundary between Streamlit and FastAPI."""
import os

import httpx


class APIError(Exception):
    def __init__(self, message: str, status: int | None = None):
        super().__init__(message)
        self.status = status


class API:
    def __init__(self, client: httpx.Client):
        self.client = client

    def request(self, method: str, path: str, **kwargs):
        try:
            response = self.client.request(method, path, **kwargs)
        except httpx.TimeoutException as exc:
            raise APIError("The request timed out. Refresh to check whether it finished before retrying.") from exc
        except (httpx.RequestError, httpx.InvalidURL) as exc:
            raise APIError("Cannot reach the backend. Start FastAPI and check API_BASE_URL.") from exc
        if response.status_code == 204:
            return None
        if not response.is_success:
            messages = {
                404: "This item is no longer available. Refresh the library.",
                413: "The PDF exceeds the backend file size limit.",
                415: "Choose a PDF file.",
                502: "The model returned an incomplete or invalid answer. Try a shorter question.",
                504: "Local generation timed out. Try a more focused question.",
            }
            try:
                detail = response.json().get("detail")
            except (ValueError, AttributeError):
                detail = None
            if response.status_code == 503:
                message = ("Local generation is unavailable. Check Ollama and its installed model."
                           if "ollama" in str(detail).lower() else "The local embedding model is unavailable.")
            elif response.status_code in (400, 409, 422) and isinstance(detail, str):
                message = detail
            else:
                message = messages.get(response.status_code, "The backend could not process this request.")
            raise APIError(message, response.status_code)
        try:
            return response.json()
        except ValueError as exc:
            raise APIError("Unexpected backend response. Check API_BASE_URL.") from exc

    def library(self) -> tuple[list[dict], list[dict]]:
        if self.request("GET", "/health") != {"status": "healthy"}:
            raise APIError("The backend is not ready.")
        return self.request("GET", "/documents"), self.request("GET", "/conversations")

    def upload(self, name: str, data: bytes) -> dict:
        return self.request("POST", "/documents", files={"file": (name, data, "application/pdf")})

    def messages(self, conversation_id: str) -> list[dict]:
        return self.request("GET", f"/conversations/{conversation_id}/messages")

    def ask(self, question: str, conversation_id: str | None, document_ids: list[str]) -> dict:
        return self.request("POST", "/chat", json={
            "question": question, "conversation_id": conversation_id, "document_ids": document_ids,
        })

    def delete(self, collection: str, item_id: str) -> None:
        if collection not in ("documents", "conversations"):
            raise ValueError("Unsupported collection")
        self.request("DELETE", f"/{collection}/{item_id}")


def connect() -> httpx.Client:
    return httpx.Client(base_url=os.getenv("API_BASE_URL", "http://127.0.0.1:8000"),
                        timeout=httpx.Timeout(300, connect=4), trust_env=False)
