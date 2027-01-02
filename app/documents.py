import asyncio
from time import perf_counter
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, File, HTTPException, Query, Request, Response, UploadFile

from app.schemas import DocumentResponse, PageResponse, SearchRequest, SearchResponse
from app.services.chunking import Chunk
from app.services import upload
from app.services.pdf_extractor import (
    EncryptedPDFError,
    InvalidPDFError,
    NoExtractableTextError,
    PageLimitError,
    extract_pdf,
)
from app.services.storage import DuplicatePDFError, StoredDocument


router = APIRouter()
documents = APIRouter(prefix="/documents", tags=["Documents"])
NOT_FOUND = {404: {"description": "Document not found"}}


async def process_upload(request: Request, file: UploadFile) -> DocumentResponse:
    """Check the parsed form and translate processing failures into HTTP errors."""
    form = await request.form()
    if len(form.multi_items()) != 1:
        raise HTTPException(422, "Submit exactly one file field.")
    try:
        name = upload.validate_upload(file.filename, file.content_type)
        # Serialize before reading so queued uploads don't each allocate 20 MiB.
        async with request.app.state.upload_lock:
            data = await file.read(upload.MAX_PDF_BYTES + 1)
            upload.validate_size(data)
            store = request.app.state.store
            digest = await asyncio.to_thread(store.check_content, data)
            result = await asyncio.get_running_loop().run_in_executor(
                request.app.state.pdf_pool, extract_pdf, data, upload.MAX_PDF_PAGES
            )
            return await asyncio.to_thread(store.save, name, data, digest, result)
    except DuplicatePDFError as exc:
        raise HTTPException(409, str(exc)) from exc
    except OSError as exc:
        raise HTTPException(500, "Unable to read or store PDF.") from exc
    except upload.UnsupportedMediaError as exc:
        raise HTTPException(415, str(exc)) from exc
    except upload.FileTooLargeError as exc:
        raise HTTPException(413, str(exc)) from exc
    except InvalidPDFError as exc:
        raise HTTPException(400, str(exc)) from exc
    except (
        upload.InvalidFilenameError,
        EncryptedPDFError,
        PageLimitError,
        NoExtractableTextError,
    ) as exc:
        raise HTTPException(422, str(exc)) from exc


@documents.post(
    "",
    status_code=201,
    responses={
        400: {"description": "Empty, unreadable, repaired or non-PDF data"},
        503: {"description": "Embedding model unavailable"},
        409: {"description": "Duplicate PDF in this session"},
        500: {"description": "PDF read or storage failed"},
        413: {"description": "File exceeds the byte limit"},
        415: {"description": "Unsupported extension or part media type"},
        422: {"description": "Invalid file field, encrypted, too many pages or no text"},
    },
)
async def create_document(
    request: Request,
    file: Annotated[
        UploadFile, File(json_schema_extra={"format": "binary", "contentMediaType": "application/pdf"})
    ],
) -> DocumentResponse:
    """Upload one PDF. Return metadata after successful extraction."""
    try:
        return await process_upload(request, file)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@documents.get("")
def list_documents(request: Request) -> list[DocumentResponse]:
    return request.app.state.store.list_metadata()


def find_document(request: Request, document_id: UUID) -> StoredDocument:
    document = request.app.state.store.get(document_id)
    if document is None:
        raise HTTPException(404, "Document not found")
    return document


@documents.get("/{document_id}", responses=NOT_FOUND)
def get_document(request: Request, document_id: UUID) -> DocumentResponse:
    return find_document(request, document_id).metadata


@documents.get("/{document_id}/pages", responses=NOT_FOUND)
def get_pages(request: Request, document_id: UUID) -> list[PageResponse]:
    pages = find_document(request, document_id).extraction.pages
    return [PageResponse(page_number=page.page_number, text=page.cleaned_text) for page in pages]


@documents.delete(
    "/{document_id}",
    status_code=204,
    responses={**NOT_FOUND, 500: {"description": "Stored PDF deletion failed"}},
)
def delete_document(request: Request, document_id: UUID) -> Response:
    try:
        removed = request.app.state.store.delete(document_id)
    except OSError as exc:
        raise HTTPException(500, "Unable to delete stored PDF.") from exc
    if not removed:
        raise HTTPException(404, "Document not found")
    return Response(status_code=204)


@documents.get("/{document_id}/chunks", responses=NOT_FOUND)
def get_chunks(request: Request, document_id: UUID, offset: int = Query(0, ge=0),
               limit: int = Query(20, ge=1, le=100)) -> list[Chunk]:
    return find_document(request, document_id).chunks[offset:offset + limit]


router.include_router(documents)


@router.post("/search", tags=["Retrieval"], responses={503: {"description": "Model unavailable"}})
def search(request: Request, body: SearchRequest) -> SearchResponse:
    """Omitted or empty document_ids searches all active documents."""
    start = perf_counter()
    try:
        hits = request.app.state.store.search(body.query, body.top_k, set(body.document_ids))
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    except OSError as exc:
        raise HTTPException(500, "Index recovery failed.") from exc
    return SearchResponse(results=hits, latency_ms=(perf_counter() - start) * 1000)
