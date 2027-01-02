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
