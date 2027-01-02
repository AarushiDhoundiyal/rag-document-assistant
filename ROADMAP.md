# Project roadmap

M0 through M9 are complete. M10 and M11 are planned.

## Verified milestones

- [x] M0 — Confirm Ubuntu, Python 3.10.12, pip, Git, shell access and the active project environment.
- [x] M1.1 — Create the package and directory layout, pin and install direct dependencies, verify imports, versions, pip consistency and Git exclusions.
- [x] M1 — Started Uvicorn with reload and verified six operations over HTTP.
  All 34 tests passed in both orders. See the [review notes](docs/milestone_notes/milestone1.md).

- [x] M2 — Verified multipart ingestion, cleaned pages, rejection paths, local storage and five synthetic benchmark sizes. See the [review](docs/milestone_notes/milestone2.md).

- [x] M3 — Verified page-local fixed and sentence-aware chunking, ranges and pagination.
- [x] M4 — Verified pinned CPU MiniLM with normalized 384-dimensional embeddings.
- [x] M5 — Verified exact FAISS search, filtering, recovery and deletion. [93 passing tests and benchmark](docs/milestone_notes/retrieval.md).

- [x] M6 — Verified local Qwen answers and page-linked citations. [115 tests passed](docs/milestone_notes/milestone6.md).

- [x] M7 — SQLite catalog, transactional document updates and verified FAISS reload and recovery.
- [x] M8 — Persistent conversations, follow-up retrieval and citation snapshots. [126 tests and real restart](docs/milestone_notes/persistence.md).

- [x] M9 — [Streamlit frontend](README.md#run-the-streamlit-application). 133 tests passed including seven client and UI cases. Chromium verified multi-upload, selection, local Qwen chat, source expansion, follow-up, history reopening and confirmed deletion.

## Milestones

| Milestone | Objective | Deliverables | Acceptance criteria |
| --- | --- | --- | --- |
| M0 Environment setup and Python prerequisites | Establish an isolated workspace | Git repository and Python environment | Shell commands run, Git reports status and Python and pip resolve inside .venv |
| M1 FastAPI and REST APIs | Learn HTTP and manage documents | FastAPI service, document routes, tests and setup guide | Start the server, exercise create, list, read and delete operations, and verify invalid requests and missing IDs in tests |
| M2 PDF upload and text extraction | Read uploaded PDFs | Upload route and PyMuPDF page extractor | A sample PDF yields expected text and page numbers. Invalid and textless files produce clear outcomes |
| M3 Intelligent text chunking | Preserve context in bounded passages | Explicit splitter with overlap and source metadata | Tests verify size limits, overlap, source mapping and empty input |
| M4 Sentence Transformers and embeddings | Represent text numerically | CPU encoder for chunks and queries | Queries and chunks produce finite vectors of matching dimension on CPU |
| M5 FAISS and semantic retrieval | Find relevant passages | CPU index, ID mapping and top-k search | A known query retrieves its expected passage in the requested results. Empty indexes are handled |
| M6 Local LLM and RAG integration | Answer from retrieved context | Prompt builder and Ollama Qwen2.5 client | A sample answer uses retrieved facts. Missing context and unavailable Ollama are handled |
| M7 SQL database and persistence | Retain document state | SQLite schema and SQLAlchemy data access | After restart, stored document and chunk IDs still resolve. Deletion leaves no orphaned references |
| M8 Conversational RAG and citations | Support follow-ups with traceable evidence | Conversation history and page citations | A follow-up uses prior context, sessions stay isolated and citations resolve to source pages |
| M9 Streamlit frontend | Make upload and chat accessible | Upload, document selection and chat views | A user can upload a PDF, ask a question and inspect citations through the UI |
| M10 Testing, evaluation and benchmarking | Measure correctness and performance | Regression suite, evaluation examples and benchmark script | A documented run reports measured retrieval quality and latency with hardware and configuration |
| M11 Docker, documentation and interview preparation | Make the project reproducible and explainable | Docker Compose configuration, runbook, design notes and interview questions | A clean CPU setup follows the guide through a sample query. Notes explain design trade-offs |

## M1 sequence

1. 1.1 Project structure and dependency management — verified above
2. 1.2 Backend development and HTTP fundamentals — studied
3. 1.3 First FastAPI application — verified startup, welcome and health routes, documentation URLs and two passing tests
4. 1.4 Document management REST APIs — verified in-memory metadata creation, listing, retrieval, deletion and validation
5. 1.5 Automated testing using Pytest — 34 cases passed in normal and reverse order. A temporary 201-to-200 mutation triggered the creation assertion.
6. 1.6 Code review, documentation and interview preparation — complete. See the [decision log](docs/design_decisions.md) and [interview guide](docs/interview_questions.md).

## M2 sequence

1. 2.1 PDF processing fundamentals — studied
2. 2.2 Dependencies and standalone extraction — 11 extractor cases passed, 45 total.
3. 2.3 Text cleaning and metadata preservation — verified raw and cleaned counts,
   blank-page positions and idempotence across 16 cleaning cases. All 62 tests passed.
4. 2.4 PDF upload API and validation — multipart creation and cleaned pages implemented.
   Verified configurable size and page limits. All 59 tests passed.
5. 2.5 Duplicate detection and file management — verified session SHA-256 checks, UUID storage, cleanup and restart behavior in temporary directories. All 70 tests passed.
6. 2.6 Automated testing and experiments — 72 passed, 0 failed, 0 skipped. Recorded seven trials per size after two warm-ups.
7. 2.7 Documentation and interview preparation — complete. Review, decisions, benchmark methodology and interview exercises documented.
