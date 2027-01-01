# Milestone 2 — PDF upload and text extraction

## Objectives and concepts learned

Accept a single text-based PDF, preserve page references, expose readable text
and manage local originals. Binary identity, rendered appearance and extracted
Unicode are distinct. A scanned page can display words without a text layer.
A renamed file can have exactly the same bytes. A visually identical re-export
can have a different digest.

## Architecture and files

```text
Multipart client → FastAPI router → header and byte checks → SHA-256 lookup
  → spawned PyMuPDF worker → raw and cleaned pages → UUID file and memory indexes
  → metadata response                       GET /documents/{id}/pages → cleaned text
```

| File | Responsibility |
| --- | --- |
| app/main.py | Lifespan, one worker process, upload lock, store, welcome and health |
| app/documents.py | Form handling, service calls, HTTP errors and document routes |
| app/schemas.py | Pydantic metadata and page responses |
| app/services/__init__.py | Service package |
| app/services/upload.py | Positive environment limits, name, MIME and size checks |
| app/services/pdf_extractor.py | PDF validation, immutable page results and character counts |
| app/services/text_cleaner.py | Conservative page-local normalization |
| app/services/storage.py | Hash lookup, exclusive file writes, indexes and deletion |
| requirements.txt | Adds PyMuPDF 1.28.2 for parsing and python-multipart 0.0.32 for form parsing |
| tests/__init__.py, tests/pdf_samples.py, tests/conftest.py | Test package, synthetic inputs and isolated client directories |
| tests/test_pdf_extractor.py, tests/test_text_cleaner.py, tests/test_upload_validation.py | Service contracts |
| tests/test_documents.py, tests/test_health.py | HTTP, storage and M1 regressions |
| bench/bench_pdf_ingestion.py | Synthetic CPU benchmark and timestamped JSON report |

## Lifecycle and design decisions

1. FastAPI parses the multipart body. Require exactly one field named `file`.
   Check its trimmed display name and declared media type. The async lock
   serializes reads of at most MAX_PDF_BYTES + 1 bytes (20 MiB default limit).
   Multipart spooling happens earlier. A separate upstream body cap would
   protect that step.
2. Hash original bytes in a thread. Check the session index before decoding.
   Hashing takes linear time in bytes. Dictionary lookup is constant on average.
3. Run `extract_pdf` in a dedicated spawned process. Open the stream with a
   context manager and reject non-PDF, repaired, encrypted or oversized
   documents (MAX_PDF_PAGES defaults to 300). Close on success or exception.
4. Number physical pages from one. Keep blank positions. Count raw Unicode
   code points including newlines. `clean_text` normalizes line endings,
   nonbreaking spaces, controls, NFC and excess blank lines. It preserves
   punctuation, internal spacing and line-break hyphens. Short single-line
   margins can lose indentation. Reject documents with no cleaned text.
5. `DocumentStore.save` rechecks duplicates under a lock. Write original bytes
   with exclusive creation to `data/uploads/<uuid>.pdf` or PDF_UPLOAD_DIR.
   Publish metadata, pages and digest after close. Failed writes trigger
   best-effort cleanup. UUID filenames keep user paths out of disk operations.
6. DELETE removes the original first. A missing file permits index cleanup.
   Other disk errors preserve records for retry. A successful delete permits
   re-upload. Restarts leave files untouched and discard pages and indexes.
   Old IDs return 404. Re-upload after restart creates another copy.

## API changes and error handling

The [M1 JSON POST](milestone1.md) is historical. The client now sends a file
and the server derives size, counts, UUID, UTC timestamp and processed status.
The obsolete tests/test_schemas.py targeted the removed JSON request model.
GET / and /health remain unchanged. GET /documents and /documents/{id}
return metadata. GET /documents/{id}/pages returns ordered cleaned pages.

| HTTP | Meaning |
| --- | --- |
| 200, 201, 204 | Read, created, deleted with empty body |
| 400 | Empty, unreadable, non-PDF or repaired content |
| 404, 409 | Unknown valid UUID, duplicate bytes in this session |
| 413, 415 | File exceeds byte limit, unsupported suffix or MIME |
| 422 | Invalid form, name or UUID, encryption, excessive pages or no usable text |
| 500 | Read, save or deletion I/O failure |

## Verification

From the project root run `.venv/bin/python -m uvicorn app.main:app` and open
[Swagger UI](http://localhost:8000/docs). Use one server worker.
Run `.venv/bin/python -m pytest -v` separately.

**72 passed, 0 failed, 0 skipped in 7.04 s.** Two dependency warnings concern
OpenTelemetry logs and Starlette's HTTPX TestClient integration. Python 3.10.12
matched all seven direct pins in the installed environment. pip check found
no broken requirements.

Synthetic fixtures exercise single, multiple, mixed, blank, whitespace,
raster-only, encrypted, malformed and truncated documents. Assertions cover
Unicode, page order, raw and cleaned counts, punctuation and idempotence.
TestClient checks all routes, spooled uploads, configured boundary values,
invalid fields, types, IDs and missing records. Temporary directories isolate
renames, repeated bytes, concurrent duplicates, same-name distinct PDFs,
partial writes, deletion failures, missing files, retries and restarts.
The real upload directory remained absent. The verbose run includes two
new cases for rasterized words without a text layer and punctuation.

## Benchmark

Run `.venv/bin/python -m bench.bench_pdf_ingestion` from the project root on
WSL Linux. [Raw runs and environment](../../results/milestone2/20270101T111130713395Z/benchmark.json)
come from an AMD Ryzen 5 5500U, WSL2, Python 3.10.12 and PyMuPDF 1.28.2.
Each run creates a new UTC directory. No PDFs are saved by the benchmark.

Generate one PDF per size outside timing. Repeat 30 fixed lines per page.
Reuse bytes for two warm-ups and seven measured trials in ascending size order.
Use perf_counter wall time. Wrap the real cleaner to sum page times during
extraction. Subtract cleaning from the extraction interval, which includes
opening, validation, page reads, result construction, closing and counting.
Check every cleaned page and raw count outside timing. Total spans SHA-256
through counting. Each column is a separate median so sums may differ.

| Pages | Bytes | Raw characters | SHA-256 ms | Extraction ms | Cleaning ms | Total ms |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 927 | 2,130 | 0.018 | 3.014 | 0.085 | 3.115 |
| 10 | 5,758 | 21,300 | 0.026 | 19.283 | 1.007 | 20.315 |
| 50 | 27,349 | 106,500 | 0.041 | 85.123 | 4.763 | 89.977 |
| 100 | 54,500 | 213,000 | 0.051 | 109.935 | 5.940 | 115.846 |
| 200 | 108,800 | 426,000 | 0.083 | 223.517 | 11.570 | 235.490 |

Doubling from 100 to 200 pages took 2.03 times as long. Extraction accounted
for about 95% of the 200-page total. From 50 to 100 pages the increase was
only 1.29 times. The 50-page trials ranged from 78.16 to 101.81 ms. Fixed
startup work, CPU frequency changes, caching and WSL scheduling could affect
the ratios. This run cannot isolate their causes.

## Limitations and future improvements

The benchmark excludes HTTP, queuing, process startup, IPC, duplicate lookup
and disk writes. Instrumentation adds overhead. Repetitive text compresses well.
These numbers cannot predict scanned, image-heavy or complex layouts. No OCR,
reading-order reconstruction or persistent index exists. One worker serializes
uploads. Input limits cannot bound expanded memory or accumulated disk usage.
Crashes can leave orphaned files. Future work could measure end-to-end latency,
add resource controls and reconcile durable metadata with files in M7.

## Interview questions and answers

1. **Why check MIME and parse the file?** A client can mislabel arbitrary bytes.
2. **Why read one extra byte?** It distinguishes exact-limit files from larger inputs.
3. **Why retain blanks?** Removing them shifts later citation page numbers.
4. **Why can visible words yield no text?** They may be raster pixels requiring OCR.
5. **Why preserve raw text?** It supports auditing cleanup and reproducing counts.
6. **Why NFC?** Canonically equivalent Unicode sequences get a consistent representation.
7. **Why hash bytes before extraction?** Renames are detected without parsing duplicates.
8. **Why a separate process?** It isolates PyMuPDF work from request threads and the event loop.
9. **Why delete the file first?** A disk failure leaves enough state for a retry.
10. **Why report medians?** A slow outlier has less influence than on a mean.

## Independent exercises

1. Use the JSON samples to calculate minimum and maximum total time per page count.
2. Write a synthetic test for two files with identical text and different PDF metadata.
