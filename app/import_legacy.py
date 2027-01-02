"""Offline, idempotent import of pre-SQL UUID PDFs. Never writes to the originals."""
import os
from collections import Counter
from pathlib import Path
from uuid import UUID

from app.main import DEFAULT_UPLOAD_DIR
from app.services.embeddings import Encoder
from app.services.pdf_extractor import PDFExtractionError, extract_pdf
from app.services.storage import DocumentStore, DuplicatePDFError
from app.services.upload import MAX_PDF_BYTES, MAX_PDF_PAGES, validate_size


def import_legacy(store: DocumentStore) -> Counter:
    counts = Counter()
    for path in sorted(store.directory.glob("*.pdf")):
        try:
            key = UUID(path.stem)
            if path.is_symlink() or not path.is_file() or path.name != f"{key}.pdf":
                counts["skipped"] += 1
                continue
            with path.open("rb") as stream:
                data = stream.read(MAX_PDF_BYTES + 1)
            validate_size(data)
            digest = store.check_content(data)
            if store.get(key):
                counts["id_conflict"] += 1
                continue
            result = extract_pdf(data, MAX_PDF_PAGES)
            store.save(path.name, data, digest, result, legacy_id=key)
            counts["imported"] += 1
        except DuplicatePDFError:
            counts["already_indexed"] += 1
        except (ValueError, OSError, PDFExtractionError):
            counts["skipped"] += 1
    return counts


if __name__ == "__main__":
    directory = Path(os.getenv("PDF_UPLOAD_DIR") or DEFAULT_UPLOAD_DIR).resolve()
    catalog = DocumentStore(directory, Encoder())
    try:
        print(dict(import_legacy(catalog)))
    finally:
        catalog.db.engine.dispose()
