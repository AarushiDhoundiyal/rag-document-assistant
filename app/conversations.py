from uuid import UUID

from fastapi import APIRouter, HTTPException, Request, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import Citation, Conversation, Document, Message, Selection
from app.schemas import (ConversationCreate, ConversationView, HistoricalCitation,
                         MessageView)

router = APIRouter(prefix="/conversations", tags=["Conversations"])


def require_conversation(session: Session, conversation_id: UUID) -> Conversation:
    row = session.get(Conversation, conversation_id)
    if row is None:
        raise HTTPException(404, "Conversation not found.")
    return row


def selected_ids(session: Session, conversation_id: UUID) -> list[UUID]:
    return list(session.scalars(select(Selection.document_id)
                                .where(Selection.conversation_id == conversation_id)
                                .order_by(Selection.document_id)))


def view(session: Session, row: Conversation) -> ConversationView:
    return ConversationView(id=row.id, title=row.title, restricted=row.restricted,
                            created_at=row.created_at, document_ids=selected_ids(session, row.id))


def create(session: Session, title: str, ids: set[UUID]) -> Conversation:
    if ids and ids != set(session.scalars(select(Document.id).where(Document.id.in_(ids)))):
        raise HTTPException(404, "One or more selected documents do not exist.")
    row = Conversation(title=title, restricted=bool(ids))
    session.add(row)
    session.flush()
    session.add_all(Selection(conversation_id=row.id, document_id=key) for key in ids)
    session.flush()
    return row


@router.post("", status_code=201)
def create_conversation(request: Request, body: ConversationCreate) -> ConversationView:
    with request.app.state.store.db.session.begin() as session:
        return view(session, create(session, body.title, set(body.document_ids)))


@router.get("")
def list_conversations(request: Request) -> list[ConversationView]:
    with request.app.state.store.db.session() as session:
        rows = session.scalars(select(Conversation).order_by(Conversation.created_at.desc()))
        return [view(session, row) for row in rows]


@router.get("/{conversation_id}")
def get_conversation(request: Request, conversation_id: UUID) -> ConversationView:
    with request.app.state.store.db.session() as session:
        return view(session, require_conversation(session, conversation_id))


@router.get("/{conversation_id}/messages")
def messages(request: Request, conversation_id: UUID) -> list[MessageView]:
    with request.app.state.store.db.session() as session:
        require_conversation(session, conversation_id)
        refs: dict[int, list[HistoricalCitation]] = {}
        citations = session.scalars(select(Citation).join(Message)
                                    .where(Message.conversation_id == conversation_id)
                                    .order_by(Citation.message_id, Citation.label))
        for c in citations:
            refs.setdefault(c.message_id, []).append(HistoricalCitation(
                label=c.label, chunk_id=c.chunk_id, document_id=c.document_id, filename=c.filename,
                page_number=c.page_number, text=c.text, score=c.score,
                source_deleted=c.live_chunk is None))
        rows = session.scalars(select(Message).where(Message.conversation_id == conversation_id)
                               .order_by(Message.id))
        return [MessageView(id=m.id, role=m.role, content=m.content, created_at=m.created_at,
                            retrieval_query=m.retrieval_query, citations=refs.get(m.id, []))
                for m in rows]


@router.delete("/{conversation_id}", status_code=204)
def delete_conversation(request: Request, conversation_id: UUID) -> Response:
    with request.app.state.store.db.session.begin() as session:
        session.delete(require_conversation(session, conversation_id))
    return Response(status_code=204)
