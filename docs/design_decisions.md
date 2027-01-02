# Design decisions

## M1 — Temporary metadata API

| Decision | Reason | Cost or alternative |
| --- | --- | --- |
| Group document operations in an APIRouter | One prefix and one place to register the routes | A separate service or repository layer has little work to do yet |
| Use separate Pydantic request and response models | Clients supply only a filename and count. The server owns identity and creation time | Inheritance shares validation rules, so revisit it if the two formats diverge |
| Key records by UUIDv4 | Identical filenames can coexist and IDs need no shared counter | IDs take more space than integers |
| Use a process-local dictionary and a short thread lock | Supports average constant-time key lookup and protects iteration during writes | No durability, transactions or coordination between workers |
| Return a bare Response for deletion | Makes the empty 204 body explicit | The handler must set the actual status on that response |
| Replace the dictionary for each API test | Exercises the real handlers while isolating records | The fixture depends on the storage implementation |

See the [milestone review](milestone_notes/milestone1.md) for verification.

## M2.4 — Multipart PDF ingestion

- Replace the M1 JSON creation contract with one required PDF file. Derive
  counts from the bytes and return metadata separately from cleaned pages.
  The old M1 examples are historical. Raw counts include extraction newlines.
- Keep metadata and extraction together under one UUID. A single insert after
  successful processing prevents incomplete records. One pop removes both.
- [PyMuPDF does not support multithreaded use](https://pymupdf.readthedocs.io/en/latest/recipes-multiprocessing.html).
  Await a single spawned process per app instance. A separate asynchronous lock
  serializes bounded reads and processing without holding the dictionary lock.
  This costs process startup, memory and interprocess copies. One server worker
  is required for consistent in-memory state.
- Use positive environment limits checked at startup. Reject encrypted documents,
  including owner-only encryption, and check page count before extracting text.
  The [upload policy](../README.md#upload-errors-and-limits) describes error
  responses and the distinction between request-body limits and file limits.

## Part 2.5

Hash the bounded original bytes with SHA-256 before extraction. Exact byte
identity catches renames. Re-exporting the same text can produce a different
PDF. The digest stays internal. UUID filenames separate identity from display
names and exclusive creation prevents overwrites.

The upload lock serializes processing. Hashing and disk writes run in worker
threads. A process-local lock protects both indexes and file changes, so slow
disk operations can delay reads. Failed writes trigger best-effort cleanup.
Crashes or cleanup failures can leave files behind. Only one server worker
is supported. See the [restart policy](../README.md#local-storage-and-restarts).

## M2.6 and M2.7 — Verification

Rasterize synthetic text to exercise valid PDFs without a text layer. Keep
punctuation and idempotence together in the cleaner tests. Document DELETE
storage errors in OpenAPI. Time cleaning within the real extractor and
subtract that interval from extraction to avoid double counting. Preserve raw
trials alongside medians in the [review](milestone_notes/milestone2.md#benchmark).

## M3–M5 — Single-worker retrieval

Use one lazy CPU MiniLM encoder per store. Its fast tokenizer provides offsets.
Page-local chunks consume 200 content tokens with a target overlap of 30.
Sentence-aware splitting can reduce overlap to keep a sentence intact.
Recheck standalone WordPiece lengths including special tokens. Reject input
that cannot fit. No source page text is rewritten by chunking.

Construct the next IndexFlatIP and snapshot before publishing a mutation under
the store lock. Rebuilding on edits fits this small local workload. Filtered
queries inspect all ranked rows before taking eligible hits. Both choices cost
linear work and large edits temporarily need extra memory.

Store only ordered IDs, an embedding signature and little-endian float32 vectors.
The active session holds the expected digest. Recovery checks the bounded size,
header, digest and vectors, rebuilding from live chunks if needed. Never read a
serialized native index. See [session limits](milestone_notes/retrieval.md).

## M6 — Local generation

Reuse the normalized query and FAISS path. Chat validates selected document
IDs inside the store lock and releases it before inference. HTTPX is now a
runtime dependency. A shared synchronous client calls local Ollama from a
FastAPI worker thread with environment proxies disabled. No paid fallback.

The prompt reserves output and chat template space and budgets UTF-8 bytes
conservatively for Qwen. Final excerpts can be shortened. Evidence is quoted,
with source-like markers escaped. Model-generated labels must belong to the
request's source set. A structured citation list supplies the suffix when
inline labels are absent. Reject conflicting or unknown labels. No similarity
cutoff is assumed. Threshold filtering can skip generation completely.

## M7–M8 — Durable retrieval and conversation isolation

SQLite supersedes M2–M6 session-only storage. SQLAlchemy sessions enforce
foreign keys. Persist the snapshot UUID, checksum and encoder signature in
the same transaction as document changes. Validate ordered chunk IDs and text
digests before reusing vectors. Regenerate from SQL on mismatch. Use one worker.

Document selection can narrow on successful turns. A separate restriction flag
prevents accidental expansion if a cascade removes the last selected document.
Save both messages and only validated citations together. Historical excerpts
survive deletion with a nulled live chunk reference. Conversation deletion
removes these snapshots. No prior assistant answer is used as document evidence.

## M9 — Streamlit client

Use a session-local selection and an explicit multi-upload form. A new chat
starts on its first successful POST. Consume pending submissions before
network I/O and avoid automatic POST retries. A disabled composer prevents
empty selections from falling back to a global search. Use plain text for
untrusted messages and excerpts, and escape dynamic Markdown labels.
The API returns message identity, retrieved count and generation model.
Keep live diagnostics in the browser session's Streamlit state, keyed by
conversation and assistant message. Saved messages remain authoritative.
