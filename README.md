# Chat with Your Documents

The goal is to build a CPU-friendly document assistant that answers questions
using passages from uploaded PDFs and points readers to the source pages.

## Current status

**Milestone 1 is complete.** The FastAPI backend serves a welcome message,
a liveness check and four operations on temporary document metadata.
It accepts JSON only for document creation. PDF uploads, persistence and
question answering are planned.

The final review on Python 3.10.12 verified all six operations over HTTP.
All 34 tests passed in normal and reverse order. See the
[Milestone 1 notes](docs/milestone_notes/milestone1.md) for the test results,
warnings and limitations, [design decisions](docs/design_decisions.md) and
[interview questions](docs/interview_questions.md).

## Try the metadata API

Start the server as described below. In [Swagger UI](http://localhost:8000/docs),
expand each operation, choose **Try it out**, enter any inputs and select **Execute**.

1. Run `GET /documents` to list metadata. A fresh server returns an empty list.
2. Run `POST /documents` with `{"filename":"notes.pdf","page_count":3}`.
   Copy the returned UUID from the 201 response.
3. Paste the UUID into `GET /documents/{document_id}` to retrieve the record.
4. Use the same UUID for `DELETE /documents/{document_id}`. Expect 204 with
   an empty body. Retrieving that ID again returns 404.

Only the filename and positive integer page count are accepted. Invalid input
or malformed IDs return 422. No file contents are read. Use a single worker.
Restarting or reloading the process clears the dictionary.

## Run locally after setup

From the project root, start the server with
`.venv/bin/python -m uvicorn app.main:app --reload`.
Open [health](http://localhost:8000/health), [Swagger UI](http://localhost:8000/docs),
[ReDoc](http://localhost:8000/redoc) or the [OpenAPI schema](http://localhost:8000/openapi.json).

## Run the tests

From the project root, run `.venv/bin/python -m pytest -v`. No running server
is required. The schema test exercises Pydantic directly. Each API test gets
a fresh in-process TestClient and document dictionary. Pytest restores the
original dictionary after each case, including each parameterized input.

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
