"""Run with python -m bench.bench_retrieval on CPU."""
import json
from datetime import datetime, timezone
from pathlib import Path
from statistics import median
from time import perf_counter

import faiss
import numpy as np

from app.services.chunking import ChunkConfig, split_page
from app.services.embeddings import DIM, Encoder


def milliseconds(operation) -> float:
    operation()
    trials = []
    for _ in range(7):
        start = perf_counter()
        operation()
        trials.append(1000 * (perf_counter() - start))
    return median(trials)


def main() -> None:
    encoder = Encoder()
    tokenizer = encoder.tokenizer
    text = " ".join(f"Task {i} acquires a lock. Other threads wait for access." for i in range(120))
    chunking = []
    for strategy in ("fixed", "sentence"):
        for size, overlap in [(100, 15), (200, 30)]:
            config = ChunkConfig(size=size, overlap=overlap, strategy=strategy)

            def split():
                return list(split_page(text, tokenizer, config))

            chunking.append(dict(strategy=strategy, size=size, overlap=overlap,
                                 chunks=len(split()), ms=milliseconds(split)))

    rng = np.random.default_rng(42)
    retrieval = []
    for rows in (100, 1000, 5000):
        matrix = rng.standard_normal((rows, DIM), dtype=np.float32)
        query = rng.standard_normal((1, DIM), dtype=np.float32)
        faiss.normalize_L2(matrix)
        faiss.normalize_L2(query)
        index = faiss.IndexFlatIP(DIM)
        index.add(matrix)

        def numpy_search():
            scores = matrix @ query[0]
            ids = np.argpartition(-scores, 2)[:3]
            return ids[np.argsort(-scores[ids])]

        def faiss_search():
            return index.search(query, 3)[1][0]

        np.testing.assert_array_equal(numpy_search(), faiss_search())
        retrieval.append(dict(rows=rows, numpy_ms=milliseconds(numpy_search),
                              faiss_ms=milliseconds(faiss_search)))
    report = dict(model=encoder.signature, numpy=np.__version__, faiss=faiss.__version__,
                  warmups=1, repetitions=7, statistic="median", top_k=3,
                  chunking=chunking, retrieval=retrieval)
    directory = Path(__file__).resolve().parents[1] / "results" / "milestone5"
    folder = directory / datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    folder.mkdir(parents=True)
    (folder / "benchmark.json").write_text(json.dumps(report, indent=2) + "\n")
    print(folder, report)


if __name__ == "__main__":
    main()
