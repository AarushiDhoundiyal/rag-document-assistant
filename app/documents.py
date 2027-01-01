from datetime import datetime, timezone
from threading import Lock
from uuid import UUID, uuid4

from fastapi import APIRouter, HTTPException, Response

from app.schemas import DocumentCreate, DocumentResponse

router = APIRouter(prefix="/documents", tags=["Documents"])
documents: dict[UUID, DocumentResponse] = {}
documents_lock = Lock()


@router.post("", status_code=201)
def create_document(data: DocumentCreate) -> DocumentResponse:
    document = DocumentResponse(
        id=uuid4(),
        filename=data.filename,
        page_count=data.page_count,
        created_at=datetime.now(timezone.utc),
    )
    with documents_lock:
        documents[document.id] = document
    return document


@router.get("")
def list_documents() -> list[DocumentResponse]:
    with documents_lock:
        return list(documents.values())


@router.get("/{document_id}", responses={404: {"description": "Document not found"}})
def get_document(document_id: UUID) -> DocumentResponse:
    with documents_lock:
        document = documents.get(document_id)
    if document is None:
        raise HTTPException(status_code=404, detail="Document not found")
    return document


@router.delete(
    "/{document_id}", status_code=204, responses={404: {"description": "Document not found"}}
)
def delete_document(document_id: UUID) -> Response:
    with documents_lock:
        removed = documents.pop(document_id, None)
    if removed is None:
        raise HTTPException(status_code=404, detail="Document not found")
    return Response(status_code=204)
