import asyncio
import os
from collections.abc import AsyncIterator
from concurrent.futures import ProcessPoolExecutor
from contextlib import asynccontextmanager
from multiprocessing import get_context
from pathlib import Path

from fastapi import FastAPI

from app.documents import router as documents_router
from app.services.storage import DocumentStore

DEFAULT_UPLOAD_DIR = Path(__file__).resolve().parents[1] / "data" / "uploads"


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    directory = Path(os.getenv("PDF_UPLOAD_DIR") or DEFAULT_UPLOAD_DIR).resolve()
    app.state.store = DocumentStore(directory)
    # Keep PyMuPDF in one dedicated process, away from request threads.
    app.state.upload_lock = asyncio.Lock()
    with ProcessPoolExecutor(max_workers=1, mp_context=get_context("spawn")) as pool:
        app.state.pdf_pool = pool
        yield


app = FastAPI(
    title="Chat with Your Documents",
    description="Upload PDFs and read cleaned page text from temporary memory.",
    version="0.2.0",
    lifespan=lifespan,
)
app.include_router(documents_router)


@app.get("/")
def welcome() -> dict[str, str]:
    return {"message": "Welcome to Chat with Your Documents!"}


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "healthy"}
