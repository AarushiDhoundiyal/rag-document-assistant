# Milestone 1 — FastAPI and REST APIs

**Complete.** The backend accepts document metadata, keeps it in memory and
supports create, list, retrieve and delete operations. No PDF is read.

## Objectives and concepts learned

Build an HTTP service, define a predictable JSON contract, distinguish input
errors from missing resources and verify behavior with repeatable tests.
The implementation demonstrates Python modules, decorators, type annotations,
Pydantic validation, UUIDs, UTC timestamps, dictionary operations, locks,
fixtures, generators and parameterized tests.

## Architecture

```text
Browser or HTTP client → Uvicorn → FastAPI → document router
                                      ↓
                         Pydantic input validation
                                      ↓
                          handler → locked dictionary
                                      ↓
                          JSON or empty HTTP response
```

TestClient calls the ASGI app directly. A separate live check covers Uvicorn,
the import path and local HTTP communication.

## Files and responsibilities

| File | Responsibility |
| --- | --- |
| app/__init__.py | Marks the regular Python package |
| app/main.py | Creates the app, includes the router and serves welcome and health |
| app/schemas.py | Validates DocumentCreate and adds server fields in DocumentResponse |
| app/documents.py | Registers the four operations and owns storage and synchronization |
| tests/conftest.py | Supplies an isolated client and restores the original store |
| tests/test_health.py | Checks welcome and liveness responses |
| tests/test_documents.py | Exercises document operations, invalid inputs and isolation |
| tests/test_schemas.py | Checks filename normalization directly |
| requirements.txt and requirements-dev.txt | Pin direct runtime and development dependencies |
| .gitignore | Excludes local environments, caches, secrets, databases and private data paths |
| README.md and ROADMAP.md | Provide setup instructions, verified progress and planned work |
| AGENTS.md | Records development and learning instructions |
| docs/design_decisions.md and docs/interview_questions.md | Record trade-offs and link to interview practice |

The final review updated README and ROADMAP, added these notes and the two
documentation guides, and removed redundant .gitkeep files from tests and
docs/milestone_notes. Application code, tests and dependency pins were unchanged.

## Dependencies and commands

Verified on Python 3.10.12 in the existing project environment.

| Direct package | Version | Purpose |
| --- | --- | --- |
| FastAPI | 0.162.5 | Routing, HTTP errors and OpenAPI |
| Uvicorn with standard extras | 0.54.0 | ASGI server and development reload |
| Pydantic | 2.14.4 | Data validation and serialization |
| Pytest | 9.2.0 | Test discovery, fixtures and assertions |
| HTTPX | 0.29.0 | HTTP client used by the installed TestClient integration |

From the repository root after [setup](../../README.md#development-setup),
run the server in one terminal and the checks in another. Stop with Ctrl+C.

```bash
.venv/bin/python -m uvicorn app.main:app --reload
```

```bash
.venv/bin/python -m pip check
.venv/bin/python -m pytest -v
```

## API endpoints

| Method and path | Success | Errors covered |
| --- | --- | --- |
| GET / | 200 welcome message | — |
| GET /health | 200 with `{"status":"healthy"}` | — |
| POST /documents | 201 with id, filename, page_count and created_at | 422 invalid body |
| GET /documents | 200 array, initially empty | — |
| GET /documents/{document_id} | 200 document | 404 missing, 422 malformed UUID |
| DELETE /documents/{document_id} | 204 empty body | 404 missing, 422 malformed UUID |

## Request lifecycle

1. Uvicorn imports app.main. Importing the document router initializes the
   schemas, dictionary and lock. Decorators register the handlers at startup.
2. For `POST /documents`, FastAPI parses JSON such as
   `{"filename":" Notes.PDF ","page_count":2}`. DocumentCreate trims outer
   whitespace, checks the suffix case-insensitively and requires a nonempty stem.
   The count must be a positive integer. Extra fields, strings, floats and
   booleans for the count are rejected before insertion.
3. create_document generates UUIDv4 and a UTC timestamp, constructs a
   DocumentResponse and stores it under the lock. The response includes
   `Notes.PDF` with its original capitalization. The UUID and time serialize as strings.
4. list_documents snapshots the values. get_document uses get and
   delete_document uses pop. A missing key raises HTTPException with 404.
   Successful deletion returns an empty Response with 204.

## Design decisions and limitations

Duplicate names are allowed. The UUID is the key. Dictionary operations average
O(1) by key, while copying the list takes O(n) time and space before serialization.
The lock protects threads in one process. Reloading clears the records and
multiple workers cannot share their dictionaries. Use one worker for the demo.
The collection is unbounded and shared by clients. The filename and page count
are client claims. Health checks only prove the service can respond.
See the [decision log](../design_decisions.md).

## Testing strategy and actual results

The final review ran all 34 cases on the existing environment. **34 passed,
0 failed** in normal order and **34 passed, 0 failed** in reverse order.
Each run reported two dependency deprecations involving OpenTelemetry logging
and Starlette's HTTPX TestClient integration. pip check found no broken requirements.
Only direct versions are pinned. A fresh installation was not tested.

The suite contains one direct model test and 33 API cases. A function-scoped
fixture replaces the store via monkeypatch and yields a TestClient. Teardown
closes the client and restores the binding. The document fixture creates its
own record through POST. Tests check invalid field locations, unchanged storage
on rejection, duplicate names, repeated deletion and preservation of other records.
Reverse order provides additional evidence of isolation.

The documented reload command started successfully. Live HTTP checks verified
all six operations, invalid input, malformed and missing IDs, an empty 204 body,
and HTTP 200 for /docs, /redoc and /openapi.json. The server was stopped.
These checks did not measure throughput or test concurrent workloads.

### Controlled mutation from Part 1.5

In a temporary copy, changing the creation status from 201 to 200 caused
test_create_document to fail with `assert 200 == 201`. One targeted test failed
as intended. The original application and test Python files were verified
byte-identical afterward. This demonstrates detection of that specific defect.

## Common mistakes

- Sending `"2"` instead of `2` produces a validation error.
- Calling response.json() on a 204 response tries to decode an empty body.
- Editing Python code during a reload demo can erase the ID you just copied.
- A documented 404 in OpenAPI still needs an explicit error path in the handler.

## Interview questions and answers

1. **How do Uvicorn and FastAPI communicate?** Uvicorn invokes the ASGI app
   with connection metadata and receive and send callables.
2. **When does a route decorator run?** At module initialization. The handler
   body runs later for matching requests.
3. **Why separate input and output models?** The server owns the ID and timestamp.
   Rejecting extras prevents clients from supplying those fields.
4. **Why use strict integers?** A count must reject booleans, numeric strings
   and floats even when they could be converted.
5. **Why use a UUID?** Two records with identical filenames can be addressed independently.
6. **Why 422 versus 404?** A malformed UUID fails validation. A valid UUID
   can pass validation and then fail lookup.
7. **Can DELETE be idempotent if the second request returns 404?** Yes.
   Both requests leave the target absent.
8. **Why lock the list operation?** Another thread could change dictionary
   membership during iteration. A snapshot under the lock avoids that race.
9. **Why does a lock fail to coordinate workers?** Each worker has its own
   address space, dictionary and lock.
10. **What does TestClient miss?** It exercises ASGI in process. A real server
    check also verifies startup, socket binding and HTTP transport.

## Independent exercises

1. Write a parameterized test for a filename supplied as a list or object.
   Verify the error location and that no record was created.
2. Create two records, attempt to delete an unrelated UUID and verify both
   original records survive the 404 response.

## Future improvements

Planned work includes reading actual PDFs in M2 and durable SQL storage in M7.
The [roadmap](../../ROADMAP.md) separates these from the verified M1 scope.
