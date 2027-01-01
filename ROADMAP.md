# Project roadmap

M0 and M1 are complete. M2 through M11 are planned. The acceptance criteria
for those milestones describe work still to be done.

## Verified milestones

- [x] M0 — Confirm Ubuntu, Python 3.10.12, pip, Git, shell access and the active project environment.
- [x] M1.1 — Create the package and directory layout, pin and install direct dependencies, verify imports, versions, pip consistency and Git exclusions.
- [x] M1 — Started Uvicorn with reload and verified six operations over HTTP.
  All 34 tests passed in both orders. See the [review notes](docs/milestone_notes/milestone1.md).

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
