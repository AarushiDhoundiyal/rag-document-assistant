# Chat with Your Documents

The goal is to build a CPU-friendly document assistant that answers questions
using passages from uploaded PDFs and points readers to the source pages.

## Current status

**Milestone 2 is complete.** The server stores original PDFs locally. Part 2.4 replaced JSON creation with a required multipart
PDF upload at `POST /documents`. Existing JSON clients must switch to a file
field named `file`. The API still serves `GET /` and `GET /health`.
Question answering and persistent metadata are planned.

### Local storage and restarts

The server saves original bytes to Git-ignored `data/uploads/<uuid>.pdf` under
the project root. Set `PDF_UPLOAD_DIR` before startup to change the directory.
Relative overrides resolve from the server working directory. Use a private
directory. The files are unencrypted and accumulate without a quota.

Within one server session, identical bytes return 409 even after renaming.
Different PDFs can share a display name. DELETE removes the PDF, metadata,
pages and hash, allowing re-upload. If the file is already missing, DELETE
still clears the record. Until then, cached pages and duplicate checks remain active.
Other deletion errors leave the record available for retry.

**Restarting or reloading clears all metadata, pages and hashes.** Existing
PDFs stay untouched. The server does not scan or reindex them. Old UUIDs
return 404 and re-uploading creates a second copy. Manage previous sessions'
files manually with the server stopped. Keep backups of important originals.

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
| 404 | Well-formed UUID absent from memory, including after deletion |
| 409 | Identical PDF bytes already registered in this session |
| 500 | Upload read, storage or deletion failed |
| 413 | File bytes exceed MAX_PDF_BYTES (default 20971520, exactly 20 MiB allowed) |
| 415 | Missing or unsupported part MIME type, or extension other than .pdf ignoring case |
| 422 | Missing file, old JSON request, repeated or extra form fields, blank name or missing filename stem, malformed UUID, encryption, more than MAX_PDF_PAGES (default 300), or no usable text |

For multiple violations, FastAPI checks the form first, then the application checks
the name and part type, byte limit, SHA-256 digest and PDF contents. The name is display data
only. The server never uses it as a filesystem path. Only successful uploads
enter memory. Change limits with positive integers before starting the server,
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

## Planned architecture and stack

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
