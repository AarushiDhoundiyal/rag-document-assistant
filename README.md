# Chat with Your Documents

The goal is to build a CPU-friendly document assistant that answers questions
using passages from uploaded PDFs and points readers to the source pages.

## Current status

**Milestones 1–9 are complete.** The server stores original PDFs locally. Part 2.4 replaced JSON creation with a required multipart
PDF upload at `POST /documents`. Existing JSON clients must switch to a file
field named `file`. The API still serves `GET /` and `GET /health`.
SQLite persists metadata, pages, chunks, conversations and citations. Local Ollama generates grounded answers.

## Run the Streamlit application

Run these in two terminals from the project root after development setup.
Keep Ollama running with `qwen2.5:1.5b` available.

**Terminal 1 — API**

```bash
.venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

**Terminal 2 — Streamlit**

```bash
API_BASE_URL=http://127.0.0.1:8000 .venv/bin/python -m streamlit run frontend/app.py --server.address 127.0.0.1 --server.port 8501
```

Open [Chat with Your Documents](http://localhost:8501). Choose one or more
text PDFs and click **Process PDFs**. Check the filenames above the chat,
then ask a question. Expand a source to see its page and excerpt. Start a
new conversation to include documents outside the current selection.
New chats are saved with the first successful answer. The frontend makes
HTTP requests only and defaults to the local API shown above.

**Developer mode** shows the original question, retrieval query, scores,
IDs and supplied chunks. Model, counts and timings are available for the
last 30 turns generated in the current browser session. Reopened history
falls back to persisted queries and citations when diagnostics are absent.
After a timeout, refresh before retrying. The backend may still finish.

### Local question answering

Start Ollama with `ollama serve` if it is not running. Install the model once with
`ollama pull qwen2.5:1.5b`. Use the server and upload instructions below, then run

```bash
curl -sS http://localhost:8000/chat -H 'Content-Type: application/json' \
  -d '{"question":"What is deadlock?","document_ids":[],"top_k":3}'
```

For a new conversation, omitted or empty selection includes all active documents. Chat rejects
unknown selected IDs (404), an empty index (409) and invalid input (422).
Standalone search retains its earlier behavior. The response includes
`answer`, `insufficient_evidence`, `sources` (excerpts sent to Qwen),
`cited_source_ids` (validated labels only), `retrieval_ms`, `generation_ms`
and `total_ms`. A cosine score measures retrieval similarity. Citation checks
verify identifiers only. Check factual support against the excerpts.

| Environment variable | Default |
| --- | --- |
| OLLAMA_BASE_URL | http://localhost:11434 |
| OLLAMA_MODEL | qwen2.5:1.5b |
| OLLAMA_TIMEOUT_SECONDS | 180 |
| OLLAMA_TEMPERATURE | 0.1 |
| OLLAMA_NUM_CTX | 4096 |
| OLLAMA_NUM_PREDICT | 384 |
| RAG_TOP_K | 3 |
| RAG_MIN_SIMILARITY | unset, no cutoff |

Set environment variables before startup. Use a trusted local Ollama server
supporting JSON schema output. Chat sends the question and selected excerpts
to that server. Invalid answers or citations return 502, unavailable models
or services return 503 and timeouts return 504. Upload and search work
independently of Ollama. See [M6 verification](docs/milestone_notes/milestone6.md).

### Persistent conversations

POST /chat creates a conversation on the first successful answer. Send the
returned `conversation_id` with the next question. Each response includes
the standalone `retrieval_query` and `citations` for validated source labels.
The original question is stored separately. A bounded rule-based rewrite
handles common pronoun follow-ups using the last four user questions.

| Method | Path | Use |
| --- | --- | --- |
| POST | /conversations | Create with e.g. `{"title":"OS","document_ids":[]}` |
| GET | /conversations | List newest first |
| GET | /conversations/{id} | Read title and selection |
| GET | /conversations/{id}/messages | Read ordered turns and citation snapshots |
| DELETE | /conversations/{id} | Remove chat, messages and citations, retaining PDFs |

A nonempty selection restricts the conversation. Omit IDs or send an empty
list to reuse its selection. A successful turn can narrow that selection.
To expand it, start another conversation. Conflicting IDs or deletion of the
last selected document produce 409. Unrestricted conversations include future
uploads. [Persistence details](docs/milestone_notes/persistence.md)

### Semantic retrieval on CPU

Run `.venv/bin/python -m uvicorn app.main:app` with one worker. Upload one
text PDF with the Swagger form or `curl -F 'file=@notes.pdf;type=application/pdf' http://localhost:8000/documents`.
A 201 response means validation, extraction, cleaning, chunking, CPU embedding,
indexing and storage succeeded. The first upload loads the pinned MiniLM model.
The server uses local weights under `models/<revision>/` when present, otherwise
the Hugging Face cache or a first-use download. Model failures return 503.
Set `EMBED_BATCH_SIZE` before startup to override 16.

- `GET /documents/{document_id}/chunks?offset=0&limit=20` returns an ordered
  array. Offset is zero-based and limit accepts 1–100. Each chunk has a UUID,
  document UUID, one-based page, zero-based document position, cleaned text,
  content token count, and half-open page character offsets `start` and `end`.
- `POST /search` returns `latency_ms` and `results` with chunk and document
  IDs, filename, page number, text and cosine score. Omit `document_ids` or
  send an empty array to search all active documents. A nonempty array limits
  eligible hits before choosing the final top K. Unknown UUIDs match nothing.
  Results may be empty. The default is three hits, with 1–100 allowed.
  Blank queries and malformed selections return 422. With active documents,
  queries exceeding 256 encoded tokens are rejected without truncation.

```bash
curl -sS http://localhost:8000/search -H 'Content-Type: application/json' \
  -d '{"query":"What are the necessary conditions for deadlock?","top_k":3,"document_ids":[]}'
```

[Retrieval verification and benchmark](docs/milestone_notes/retrieval.md)

### Local storage and restarts

The server saves original bytes to Git-ignored `data/uploads/<uuid>.pdf` under
the project root. Set `PDF_UPLOAD_DIR` before startup to change the directory.
Relative overrides resolve from the server working directory. Use a private
directory. The files are unencrypted and accumulate without a quota.

Across restarts, identical bytes return 409 even after renaming.
Different PDFs can share a display name. DELETE removes the PDF, metadata,
pages and hash, allowing re-upload. If the file is already missing, DELETE
still clears the record. Until then, cached pages and duplicate checks remain active.
Other deletion errors leave the record available for retry.

Restarting reloads the database and verifies the FAISS snapshot. The default
catalog is `data/uploads.sqlite3` beside `data/uploads/`. PDF_UPLOAD_DIR selects
a directory and its sibling database named after the directory. Keep the
database, PDFs and sibling indexes private and backed up. Use one server worker.
To register old UUID files with the server stopped, run
`.venv/bin/python -m app.import_legacy`. Existing bytes are never overwritten.
A legacy filename defaults to its UUID name and creation time to file mtime.
Unregistered duplicate files remain untouched and can be imported again if
their indexed copy is later removed and the importer is rerun.

Deleting a document preserves historical conversation excerpts, filenames and
IDs with `source_deleted=true`. Delete those conversations to remove their history.

`app.services.pdf_extractor.extract_pdf(pdf_bytes)` accepts PDF bytes and returns
`pages`, `page_count` and `total_character_count`. Each page has a one-based
`page_number`, raw `text` and `character_count` including spaces and newlines.
Blank pages keep their positions. Invalid or repaired PDFs, password-required
files and documents without usable text raise subclasses of `PDFExtractionError`.
Part 2.3 adds `page.cleaned_text`, `page.cleaned_character_count` and
`result.total_cleaned_character_count`. Existing counts still measure the raw
strings. Both count Unicode code points, including retained whitespace.
The pages endpoint returns the cleaned representation.

The standalone `app.services.text_cleaner.clean_text` function normalizes
line endings, non-breaking spaces and Unicode (NFC), removes stray ASCII
controls and trailing whitespace, and keeps at most one blank line between
paragraphs. It preserves internal spacing and line-break hyphens. On a single
line, one to three leading spaces are treated as padding. Longer indentation,
leading tabs and multiline indentation are retained.

## Try the upload API

Start the server as described below. In [Swagger UI](http://localhost:8000/docs),
expand an operation, choose **Try it out**, supply inputs and select **Execute**.

1. Open `POST /documents`. Choose a small text-based PDF for the required
   `file` field. Send it as `application/pdf`. Omit all other fields.
2. Copy the returned UUID from the 201 response. Metadata includes `id`,
   `filename` (trimmed display name), `file_size_bytes`, `page_count`,
   `total_character_count` (raw Unicode code points including newlines),
   `created_at` (UTC) and `status` (`processed`). The response waits for extraction.
3. Use `GET /documents` and `GET /documents/{document_id}` for metadata (200).
4. Use `GET /documents/{document_id}/pages` for an ordered array of
   `page_number` and cleaned `text` (200). Blank pages have empty strings.
5. Use `DELETE /documents/{document_id}` to remove the whole record (204,
   empty body). Repeat either lookup to observe 404.

### Upload errors and limits

| Status | Policy |
| --- | --- |
| 400 | Empty file, non-PDF bytes, unreadable or automatically repaired PDF. Malformed multipart framing can also fail during parsing. |
| 404 | Well-formed UUID absent from SQLite, including after deletion |
| 409 | Identical PDF bytes already registered in SQLite |
| 500 | Upload read, storage or deletion failed |
| 413 | File bytes exceed MAX_PDF_BYTES (default 20971520, exactly 20 MiB allowed) |
| 415 | Missing or unsupported part MIME type, or extension other than .pdf ignoring case |
| 422 | Missing file, old JSON request, repeated or extra form fields, blank name or missing filename stem, malformed UUID, encryption, more than MAX_PDF_PAGES (default 300), or no usable text |

For multiple violations, FastAPI checks the form first, then the application checks
the name and part type, byte limit, SHA-256 digest and PDF contents. The name is display data
only. The server never uses it as a filesystem path. Only successful uploads
enter the catalog. Change limits with positive integers before starting the server,
for example `MAX_PDF_BYTES=1048576 MAX_PDF_PAGES=10 .venv/bin/python -m uvicorn app.main:app`.

Use one Uvicorn worker. One spawned process handles extraction sequentially.
The endpoint reads at most the configured byte limit plus one byte from the
parsed file. Multipart parsing can already use memory and temporary disk space.
For a public deployment enforce a separate request-body cap upstream, allowing
for multipart framing. Input limits do not bound expanded PDF memory, processing
time, retained records or response sizes.

See the [Milestone 1 notes](docs/milestone_notes/milestone1.md) for the historical
JSON contract and the [decision log](docs/design_decisions.md) for the current design.

## Run locally after setup

From the project root, start the server with
`.venv/bin/python -m uvicorn app.main:app --reload`.
Open [health](http://localhost:8000/health), [Swagger UI](http://localhost:8000/docs),
[ReDoc](http://localhost:8000/redoc) or the [OpenAPI schema](http://localhost:8000/openapi.json).

## Run the tests

From the project root, run `.venv/bin/python -m pytest -v`. No running server
is required. Each API test starts with an empty store and uses a Pytest
temporary directory for uploaded PDFs. The restart test reuses its own
directory across two server sessions.
Run `.venv/bin/python -m pytest -q tests/test_pdf_extractor.py` for the
standalone extractor tests. They generate synthetic files in memory.

For offline doubles use `.venv/bin/python -m pytest -m "not real_model"`.
For the complete suite with cached weights and local Ollama use
`RUN_REAL_CHAT=1 RUN_REAL_MODEL=1 HF_HUB_OFFLINE=1 .venv/bin/python -m pytest -q`.

## Milestone 2 verification

The [engineering review](docs/milestone_notes/milestone2.md) records 72 passing
tests, zero failures and zero skips. Run `.venv/bin/python -m bench.bench_pdf_ingestion`
from the project root on WSL to generate synthetic PDFs in memory and write
raw timings and medians under `results/milestone2/<UTC timestamp>/benchmark.json`.
The 200-page median was 235.49 ms for hashing, extraction and cleaning.
This excludes HTTP, worker transfers and storage.

## Development setup

From the project root on Ubuntu, use Python 3.10. Skip the first command
if the project already has a virtual environment.

```bash
python3.10 -m venv .venv
.venv/bin/python -m pip install -r requirements-dev.txt
.venv/bin/python -m pip check
```

For runtime dependencies alone, use requirements.txt. Both files pin direct
versions. Indirect dependencies can change between installations.
Keep private documents under uploads/ or private/ and secrets in .env.
Check Git status before staging files.

## Architecture and planned deployment

- **Ingestion** — Streamlit sends a PDF to a Python FastAPI backend served
  by Uvicorn. PyMuPDF extracts page text. Python code splits it into chunks
  with page references. Sentence Transformers embeds the chunks for FAISS CPU.
  SQLite and SQLAlchemy store document metadata and chunk references.
- **Questions** — FastAPI validates input with Pydantic. The same embedding
  model encodes the question. FAISS retrieves nearby chunks. Python builds
  a prompt for Qwen2.5 running in Ollama. Streamlit displays the answer
  and its citations.
- **Deployment** — Docker Compose will run the services together.

See the [roadmap](ROADMAP.md) for deliverables and acceptance criteria.
