# M7 and M8 — Persistence and conversational RAG

Use one local Uvicorn worker. See the [conversation API](../../README.md#persistent-conversations).
SQLAlchemy 2.0.44 uses Python's SQLite driver. Schema initialization creates
missing tables without dropping existing ones.

| Table | Responsibility |
| --- | --- |
| documents | UUID, filename, unique byte digest, size, counts, status, UTC timestamp, chunk settings and embedding signature |
| pages | Physical page number, original text and cleaned text keyed by document |
| chunks | Persistent UUID, page reference, document position, token count, character range and text |
| index_snapshot | Current FAISS generation, checksum and embedding signature |
| conversations | UUID, title, timestamp and restriction flag |
| conversation_documents | Selected document IDs per conversation |
| messages | Ordered user and assistant text, timestamps and separate retrieval query |
| citations | Assistant message, label, exact source snapshot and nullable live chunk reference |

## Recovery and deletion

A valid snapshot restores normalized rows without inference. Deleted, stale or
corrupt snapshots rebuild from SQLite chunk text with the current encoder.
Original PDFs stay on disk. Legacy import skips duplicate bytes, unsupported
files and conflicts, retaining originals. Data and snapshots are unencrypted.

Stage a replacement index before committing changes. Failed uploads roll back
SQL and remove newly created files. Deletion uses a temporary hard link on
the same filesystem to restore the PDF on commit failure. Hard links must be
supported. SQLite and filesystem operations cannot share a single crash-atomic
commit. After abrupt shutdown check for orphaned PDFs, snapshots and pending
backup files. Back up all data together with the server stopped.

Foreign keys cascade document removal to pages, chunks and selections.
Historical assistant citations keep UUIDs, page, excerpt, filename, label
and cosine score. Deletion sets the live reference to null and exposes
source_deleted. Conversation removal cascades through messages and citations.

## Conversation behavior and limits

Turns are serialized within the local worker. No transaction stays open during
LLM inference. Save each successful message pair and its cited passages in
one transaction. The last four user requests can supply a short topic for
common English pronoun and continuation patterns. Ambiguous questions can
remain unresolved. The rewritten query retrieves fresh evidence. Assistant
history is excluded from the grounded prompt. Citation validation checks IDs,
not whether every claim follows from the passage.

## Verification

126 passed, zero failures or skips, two existing warnings in 56.44 seconds
with both real-model flags enabled. Test fixtures redirect PDFs, indexes and
the database to temporary locations. Rollback tests inject SQL commit failures.
A separate two-process Uvicorn smoke test used a synthetic OS PDF, MiniLM,
FAISS and local Qwen. After a restart the same UUID and index generation
were available, the duplicate returned 409, and both messages were restored.
The follow-up "What are its necessary conditions?" became "What are deadlock's
necessary conditions?" and produced all four conditions with source labels.
The original conversation then contained four ordered messages.
