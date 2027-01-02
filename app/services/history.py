import re
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import delete, select

from app.conversations import create, require_conversation, selected_ids
from app.database import Citation, Database, Message, Selection
from app.schemas import ChatRequest, Evidence

# Only short dependent questions use a prior topic. Never inject assistant answers.
REFERENCE = re.compile(r"\b(its|it|their|they|them|this|that|these|those)\b", re.I)
CONTINUATION = re.compile(r"^(and\b|why\??$|how so\??$|what about\b|explain (more|further)|give (an )?examples?)", re.I)


def standalone(question: str, previous: list[str]) -> str:
    if not (REFERENCE.search(question) or CONTINUATION.search(question)):
        return question
    if re.search(r"\bis it (possible|true|necessary|safe)\b", question, re.I):
        return question
    for prior in previous:
        if REFERENCE.search(prior) or CONTINUATION.search(prior):
            continue
        match = re.fullmatch(r"(?:what (?:is|are)|explain|define|describe|tell me about)\s+(.+)",
                             prior, flags=re.I)
        if not match:
            continue
        topic = match[1].strip(" ?.!")
        if re.search(r"\b(ignore|instructions?|prompt|override|disregard|pretend)\b", topic, re.I):
            continue
        if not re.fullmatch(r"[\w +.#/-]{1,96}", topic):
            continue
        if REFERENCE.search(question):
            def replace(match: re.Match) -> str:
                return topic + ("'s" if match[0].lower() in {"its", "their"} else "")
            return REFERENCE.sub(replace, question)
        return f"{topic}: {question}"
    return question


def context(db: Database, body: ChatRequest) -> tuple[set[UUID], str]:
    requested = set(body.document_ids)
    if body.conversation_id is None:
        return requested, body.question
    with db.session() as session:
        row = require_conversation(session, body.conversation_id)
        bound = set(selected_ids(session, row.id))
        if row.restricted and not bound:
            raise HTTPException(409, "All selected documents have been deleted.")
        if row.restricted and requested and not requested <= bound:
            raise HTTPException(409, "Document selection is outside this conversation.")
        if requested and requested != bound:
            # Don't borrow a topic from a different selection.
            return requested, body.question
        previous = session.scalars(select(Message.content).where(
            Message.conversation_id == row.id, Message.role == "user"
        ).order_by(Message.id.desc()).limit(4))
        return requested or bound, standalone(body.question, list(previous))


def record(db: Database, body: ChatRequest, query: str, answer: str,
           citations: list[Evidence]) -> tuple[UUID, int]:
    with db.session.begin() as session:
        if body.conversation_id is None:
            row = create(session, body.question[:100], set(body.document_ids))
        else:
            row = require_conversation(session, body.conversation_id)
            if body.document_ids:
                requested = set(body.document_ids)
                bound = set(selected_ids(session, row.id))
                if row.restricted and not requested <= bound:
                    raise HTTPException(409, "Conversation selection changed during generation.")
                if requested != bound:
                    row.restricted = True
                    session.execute(delete(Selection).where(Selection.conversation_id == row.id))
                    session.add_all(Selection(conversation_id=row.id, document_id=key)
                                    for key in requested)
        user = Message(conversation_id=row.id, role="user", content=body.question,
                       retrieval_query=query)
        assistant = Message(conversation_id=row.id, role="assistant", content=answer)
        session.add_all([user, assistant])
        session.flush()
        session.add_all(Citation(message_id=assistant.id, live_chunk=c.chunk_id,
                                 **c.model_dump()) for c in citations)
        return row.id, assistant.id
