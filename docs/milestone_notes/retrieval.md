# M3–M5 verification

The upload path now passes cleaned pages through `chunking.py`, `embeddings.py`
and `retrieval.py` before the store publishes metadata. Use `ChunkConfig` for
fixed or sentence splitting. The default sentence heuristic uses punctuation
and paragraphs, with token windows for long sentences. It can split abbreviations.
Offsets refer to Python code points in each cleaned page.

MiniLM revision `1110a243fdf4706b3f48f1d95db1a4f5529b4d41` runs on CPU.
The shared encoder checks dimensions, finite values and unit norms.
The service supports one worker. It persists raw exact-index rows in an
`indexes/` directory beside the upload directory. Keep both directories private.
A missing in-memory row set triggers snapshot recovery. A missing, corrupt or
incompatible snapshot causes re-embedding from active chunks. The internal
`DocumentStore.rebuild()` forces regeneration. Earlier sessions' snapshots
can remain on disk and are never imported into a new session. As in M2, restart
clears the catalog. There is no cross-restart retrieval. Obsolete files can
remain after crashes or cleanup errors.

## Tests

Python 3.10.12, CPU torch 2.8.0+cpu, Sentence Transformers 5.1.2,
Transformers 4.57.3, NumPy 1.26.4 and FAISS CPU 1.10.0.
The full suite with RUN_REAL_MODEL=1 and HF_HUB_OFFLINE=1 passed 93 cases
in 16.26 seconds, including the original 72. Two dependency warnings remain.
Three synthetic PDFs each started with a blank page. Top hits were os.pdf
for deadlock (0.8013), food.pdf for dough (0.6498) and space.pdf for orbital
motion (0.5330), all on page 2. These are smoke checks on three topics.

## Benchmark

```bash
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 HF_HUB_OFFLINE=1 .venv/bin/python -m bench.bench_retrieval
```

[Saved medians](../../results/milestone5/20270102T080157769374Z/benchmark.json)
use one warm-up and seven timed repetitions per case on the Ryzen 5 5500U.
The same 120 synthetic sentence pairs were split with the real tokenizer.

| Strategy | Size / overlap | Chunks | Median ms |
| --- | ---: | ---: | ---: |
| Fixed | 100 / 15 | 19 | 21.187 |
| Sentence | 100 / 15 | 19 | 19.282 |
| Fixed | 200 / 30 | 9 | 17.059 |
| Sentence | 200 / 30 | 10 | 17.951 |

Top-three row IDs matched at each size for seeded normalized 384-dimensional
float32 inputs. Search timing excludes model inference, HTTP and index creation.

| Rows | NumPy ms | FAISS ms |
| ---: | ---: | ---: |
| 100 | 0.0111 | 0.0076 |
| 1,000 | 0.0406 | 0.0466 |
| 5,000 | 0.7824 | 0.5223 |

The faster implementation varied by size. These short trials measure local
lookup cost and cannot establish general throughput or retrieval quality.
