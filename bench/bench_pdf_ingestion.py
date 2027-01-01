"""Run from the project root with python -m bench.bench_pdf_ingestion."""

import hashlib
import json
import platform
from datetime import datetime, timezone
from pathlib import Path
from statistics import median
from time import perf_counter
from unittest.mock import patch

import pymupdf

from app.services import pdf_extractor
from app.services.text_cleaner import clean_text

WARMUPS = 2
REPETITIONS = 7
PAGE_COUNTS = (1, 10, 50, 100, 200)
TEXT = "\n".join(
    f"Line {i:02d}. A database index speeds up lookups and uses additional space."
    for i in range(1, 31)
)


def generate_pdf(count: int) -> bytes:
    with pymupdf.open() as document:
        for _ in range(count):
            document.new_page().insert_text((54, 60), TEXT, fontsize=10)
        return document.tobytes(no_new_id=True)


def measure(data: bytes, count: int) -> dict[str, float]:
    cleaning = 0.0

    def timed_clean(text: str) -> str:
        nonlocal cleaning
        start = perf_counter()
        result = clean_text(text)
        cleaning += perf_counter() - start
        return result

    # Instrument only this single-process run. Restore the cleaner on exit.
    with patch.object(pdf_extractor, "clean_text", timed_clean):
        start = perf_counter()
        hashlib.sha256(data).hexdigest()
        hashed = perf_counter()
        result = pdf_extractor.extract_pdf(data, max_pages=300)
        characters = result.total_character_count
        end = perf_counter()

    if result.page_count != count or characters != count * (len(TEXT) + 1):
        raise ValueError("Unexpected extracted page or character count")
    if not cleaning or any(page.cleaned_text != TEXT for page in result.pages):
        raise ValueError("Check the cleaner instrumentation or generated text")
    return {
        "sha256": (hashed - start) * 1000,
        "extraction": (end - hashed - cleaning) * 1000,
        "cleaning": cleaning * 1000,
        "total": (end - start) * 1000,
    }


def main() -> None:
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    cpu = next((line.split(":", 1)[1].strip() for line in
                Path("/proc/cpuinfo").read_text().splitlines()
                if line.startswith("model name")), platform.machine())
    cases = []
    for count in PAGE_COUNTS:
        data = generate_pdf(count)
        for _ in range(WARMUPS):
            measure(data, count)
        runs = [measure(data, count) for _ in range(REPETITIONS)]
        medians = {key: median(run[key] for run in runs) for key in runs[0]}
        case = {
            "pages": count, "bytes": len(data), "raw_characters": count * (len(TEXT) + 1),
            "median_ms": medians, "runs_ms": runs,
        }
        cases.append(case)
        print(count, len(data), case["raw_characters"], medians)

    directory = Path(__file__).resolve().parents[1] / "results" / "milestone2" / timestamp
    directory.mkdir(parents=True)
    report = {
        "utc": timestamp, "cpu": cpu, "platform": platform.platform(),
        "python": platform.python_version(), "pymupdf": pymupdf.VersionBind,
        "warmups_per_size": WARMUPS, "repetitions": REPETITIONS,
        "lines_per_page": len(TEXT.splitlines()), "cases": cases,
    }
    (directory / "benchmark.json").write_text(json.dumps(report, indent=2) + "\n")
    print(directory)


if __name__ == "__main__":
    main()
