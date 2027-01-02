from datetime import datetime, timezone
from pathlib import Path
from uuid import UUID, uuid4

from sqlalchemy import (JSON, ForeignKey, ForeignKeyConstraint, UniqueConstraint,
                        URL, create_engine, event)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


class Base(DeclarativeBase):
    pass


class Document(Base):
    __tablename__ = "documents"
    id: Mapped[UUID] = mapped_column(primary_key=True)
    filename: Mapped[str]
    digest: Mapped[str] = mapped_column(unique=True)
    file_size_bytes: Mapped[int]
    page_count: Mapped[int]
    chunk_count: Mapped[int]
    total_character_count: Mapped[int]
    status: Mapped[str]
    created_at: Mapped[str] = mapped_column(index=True)
    chunk_config: Mapped[dict] = mapped_column(JSON)
    embedding: Mapped[str]


class Page(Base):
    __tablename__ = "pages"
    document_id: Mapped[UUID] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"), primary_key=True)
    page_number: Mapped[int] = mapped_column(primary_key=True)
    raw_text: Mapped[str]
    cleaned_text: Mapped[str]


class ChunkRow(Base):
    __tablename__ = "chunks"
    __table_args__ = (
        ForeignKeyConstraint(["document_id", "page_number"], ["pages.document_id", "pages.page_number"],
                             ondelete="CASCADE"),
        UniqueConstraint("document_id", "position"),
    )
    sequence: Mapped[int] = mapped_column(primary_key=True)
    id: Mapped[UUID] = mapped_column(unique=True)
    document_id: Mapped[UUID]
    page_number: Mapped[int]
    position: Mapped[int]
    start: Mapped[int]
    end: Mapped[int]
    token_count: Mapped[int]
    text: Mapped[str]


class Snapshot(Base):
    __tablename__ = "index_snapshot"
    id: Mapped[int] = mapped_column(primary_key=True)
    generation: Mapped[UUID]
    checksum: Mapped[str]
    signature: Mapped[str]


class Conversation(Base):
    __tablename__ = "conversations"
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    title: Mapped[str]
    restricted: Mapped[bool]
    created_at: Mapped[str] = mapped_column(default=now, index=True)


class Selection(Base):
    __tablename__ = "conversation_documents"
    conversation_id: Mapped[UUID] = mapped_column(ForeignKey("conversations.id", ondelete="CASCADE"), primary_key=True)
    document_id: Mapped[UUID] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"), primary_key=True, index=True)


class Message(Base):
    __tablename__ = "messages"
    id: Mapped[int] = mapped_column(primary_key=True)
    conversation_id: Mapped[UUID] = mapped_column(ForeignKey("conversations.id", ondelete="CASCADE"), index=True)
    role: Mapped[str]
    content: Mapped[str]
    retrieval_query: Mapped[str | None]
    created_at: Mapped[str] = mapped_column(default=now)


class Citation(Base):
    __tablename__ = "citations"
    message_id: Mapped[int] = mapped_column(ForeignKey("messages.id", ondelete="CASCADE"), primary_key=True)
    label: Mapped[str] = mapped_column(primary_key=True)
    # Snapshot fields survive source deletion. Only the live pointer is nulled.
    live_chunk: Mapped[UUID | None] = mapped_column(ForeignKey("chunks.id", ondelete="SET NULL"), index=True)
    document_id: Mapped[UUID]
    chunk_id: Mapped[UUID]
    filename: Mapped[str]
    page_number: Mapped[int]
    text: Mapped[str]
    score: Mapped[float]


class Database:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.engine = create_engine(URL.create("sqlite", database=str(path)),
                                    connect_args={"check_same_thread": False, "timeout": 15})

        @event.listens_for(self.engine, "connect")
        def configure(connection, _):
            connection.execute("PRAGMA foreign_keys=ON")

        Base.metadata.create_all(self.engine)
        self.session = sessionmaker(self.engine, expire_on_commit=False)
