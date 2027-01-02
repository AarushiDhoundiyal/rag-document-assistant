import os

import httpx
from pydantic import BaseModel, ConfigDict, Field, HttpUrl, ValidationError


class ChatConfig(BaseModel):
    model_config = ConfigDict(frozen=True, allow_inf_nan=False)
    base_url: HttpUrl = HttpUrl("http://localhost:11434")
    model: str = Field("qwen2.5:1.5b", pattern=r"^[\w./:-]+$")
    timeout: float = Field(180, gt=0)
    temperature: float = Field(0.1, ge=0, le=2)
    context: int = Field(4096, ge=1024, le=32768)
    max_tokens: int = Field(384, ge=1, le=4096)
    top_k: int = Field(3, ge=1, le=100)
    threshold: float | None = Field(None, ge=-1, le=1)

    @classmethod
    def from_env(cls) -> "ChatConfig":
        names = dict(base_url="OLLAMA_BASE_URL", model="OLLAMA_MODEL",
                     timeout="OLLAMA_TIMEOUT_SECONDS", temperature="OLLAMA_TEMPERATURE",
                     context="OLLAMA_NUM_CTX", max_tokens="OLLAMA_NUM_PREDICT",
                     top_k="RAG_TOP_K", threshold="RAG_MIN_SIMILARITY")
        settings = cls.model_validate({k: os.environ[v] for k, v in names.items() if v in os.environ})
        if settings.max_tokens + 768 >= settings.context:
            raise ValueError("Increase OLLAMA_NUM_CTX or reduce OLLAMA_NUM_PREDICT.")
        return settings


class GenerationError(Exception):
    def __init__(self, status: int, message: str):
        self.status = status
        super().__init__(message)


class AssistantMessage(BaseModel):
    role: str = Field(pattern="^assistant$")
    content: str = Field(min_length=1)


class ChatResult(BaseModel):
    message: AssistantMessage
    done: bool = Field(strict=True)
    done_reason: str | None = None


class GroundedAnswer(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    answer: str = Field(min_length=1)
    citations: list[str]


class Ollama:
    def __init__(self, config: ChatConfig, client: httpx.Client):
        self.config = config
        self.client = client

    def generate(self, messages: list[dict[str, str]], labels: list[str]) -> GroundedAnswer:
        cfg = self.config
        schema = GroundedAnswer.model_json_schema()
        schema["properties"]["citations"]["items"]["enum"] = labels
        payload = {
            "format": schema,
            "model": cfg.model, "stream": False, "messages": messages,
            "options": {"temperature": cfg.temperature, "num_ctx": cfg.context,
                        "num_predict": cfg.max_tokens, "num_gpu": 0},
        }
        try:
            response = self.client.post("/api/chat", json=payload)
        except httpx.TimeoutException as exc:
            raise GenerationError(504, "Ollama timed out. Check OLLAMA_TIMEOUT_SECONDS.") from exc
        except httpx.RequestError as exc:
            raise GenerationError(503, "Cannot reach Ollama. Check ollama serve and OLLAMA_BASE_URL.") from exc
        if response.status_code == 404:
            raise GenerationError(503, f"Ollama model unavailable. Run ollama pull {cfg.model}.")
        if response.status_code in (429, 503):
            raise GenerationError(503, "Ollama is busy or unavailable.")
        if response.status_code != 200:
            raise GenerationError(502, f"Ollama returned HTTP {response.status_code}.")
        try:
            result = ChatResult.model_validate_json(response.content)
        except ValidationError as exc:
            raise GenerationError(502, "Invalid Ollama chat response.") from exc
        answer = result.message.content.strip()
        if not result.done or result.done_reason not in (None, "stop") or not answer:
            raise GenerationError(502, "Empty or incomplete Ollama answer. Check OLLAMA_NUM_PREDICT.")
        try:
            return GroundedAnswer.model_validate_json(answer)
        except ValidationError as exc:
            raise GenerationError(502, "Malformed structured answer from Ollama.") from exc
