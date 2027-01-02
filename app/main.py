import asyncio
import os
from collections.abc import AsyncIterator
from concurrent.futures import ProcessPoolExecutor
from contextlib import asynccontextmanager
from multiprocessing import get_context
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app.services.embeddings import Encoder, RetrievalError

from app.documents import router as documents_router
from app.services.storage import DocumentStore

DEFAULT_UPLOAD_DIR = Path(__file__).resolve().parents[1] / "data" / "uploads"


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    directory = Path(os.getenv("PDF_UPLOAD_DIR") or DEFAULT_UPLOAD_DIR).resolve()
    app.state.store = DocumentStore(directory, Encoder())
    # Keep PyMuPDF in one dedicated process, away from request threads.
    app.state.upload_lock = asyncio.Lock()
    with ProcessPoolExecutor(max_workers=1, mp_context=get_context("spawn")) as pool:
        app.state.pdf_pool = pool
        yield


app = FastAPI(
    title="Chat with Your Documents",
    description="Upload PDFs and search their page-linked chunks on CPU.",
    version="0.5.0",
    lifespan=lifespan,
)
app.include_router(documents_router)


@app.get("/")
def welcome() -> dict[str, str]:
    return {"message": "Welcome to Chat with Your Documents!"}


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "healthy"}


@app.exception_handler(RetrievalError)
async def retrieval_error(request: Request, exc: RetrievalError) -> JSONResponse:
    return JSONResponse(status_code=503, content={"detail": str(exc)})
