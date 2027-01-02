import asyncio
import os
from collections.abc import AsyncIterator
from concurrent.futures import ProcessPoolExecutor
from contextlib import asynccontextmanager
from multiprocessing import get_context
from pathlib import Path

import httpx
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse

from app.services.embeddings import Encoder, RetrievalError

from sqlalchemy.exc import SQLAlchemyError
from app.conversations import router as conversations_router
from app.documents import router as documents_router
from app.services.storage import DocumentStore, EmptyIndexError, MissingDocumentError
from app.schemas import ChatRequest, ChatResponse
from app.services.ollama import ChatConfig, GenerationError, Ollama
from app.services.rag import answer_question

DEFAULT_UPLOAD_DIR = Path(__file__).resolve().parents[1] / "data" / "uploads"


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    directory = Path(os.getenv("PDF_UPLOAD_DIR") or DEFAULT_UPLOAD_DIR).resolve()
    app.state.store = DocumentStore(directory, Encoder())
    # Keep PyMuPDF in one dedicated process, away from request threads.
    app.state.upload_lock = asyncio.Lock()
    with ProcessPoolExecutor(max_workers=1, mp_context=get_context("spawn")) as pool:
        app.state.pdf_pool = pool
        config = ChatConfig.from_env()
        with httpx.Client(base_url=str(config.base_url), timeout=config.timeout, trust_env=False) as client:
            app.state.llm = Ollama(config, client)
            try:
                yield
            finally:
                app.state.store.db.engine.dispose()


app = FastAPI(
    title="Chat with Your Documents",
    description="Upload PDFs and ask questions with local, page-linked evidence.",
    version="0.8.0",
    lifespan=lifespan,
)
app.include_router(documents_router)
app.include_router(conversations_router)


@app.exception_handler(SQLAlchemyError)
async def database_error(request: Request, exc: SQLAlchemyError) -> JSONResponse:
    return JSONResponse(status_code=500, content={"detail": "Database operation failed."})


@app.get("/")
def welcome() -> dict[str, str]:
    return {"message": "Welcome to Chat with Your Documents!"}


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "healthy"}


@app.exception_handler(RetrievalError)
async def retrieval_error(request: Request, exc: RetrievalError) -> JSONResponse:
    return JSONResponse(status_code=503, content={"detail": str(exc)})


@app.post("/chat", tags=["RAG"], responses={
    404: {"description": "Unknown document"}, 409: {"description": "Empty index"},
    502: {"description": "Invalid generation"}, 503: {"description": "Model unavailable"},
    504: {"description": "Ollama timeout"},
})
def chat(body: ChatRequest, request: Request) -> ChatResponse:
    try:
        return answer_question(body, request.app.state.store, request.app.state.llm)
    except MissingDocumentError as exc:
        raise HTTPException(404, str(exc)) from exc
    except EmptyIndexError as exc:
        raise HTTPException(409, str(exc)) from exc
    except GenerationError as exc:
        raise HTTPException(exc.status, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    except OSError as exc:
        raise HTTPException(500, "Index recovery failed.") from exc
