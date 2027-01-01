import os

from app.services.pdf_extractor import InvalidPDFError


def positive_limit(name: str, default: int) -> int:
    value = int(os.getenv(name, str(default)))
    if value <= 0:
        raise ValueError(f"{name} must be positive.")
    return value


MAX_PDF_BYTES = positive_limit("MAX_PDF_BYTES", 20 * 1024 * 1024)
MAX_PDF_PAGES = positive_limit("MAX_PDF_PAGES", 300)


class InvalidFilenameError(ValueError):
    """The file part lacks a usable display name."""


class UnsupportedMediaError(ValueError):
    """The filename or declared media type is unsupported."""


class FileTooLargeError(ValueError):
    """The actual PDF data exceeds the configured limit."""


def validate_upload(filename: str | None, content_type: str | None) -> str:
    name = (filename or "").strip()
    if not name or name.lower() == ".pdf":
        raise InvalidFilenameError("A nonempty filename is required.")
    media_type = (content_type or "").partition(";")[0].strip().lower()
    if not name.lower().endswith(".pdf") or media_type != "application/pdf":
        raise UnsupportedMediaError("Expected a .pdf filename and application/pdf.")
    return name


def validate_size(data: bytes) -> None:
    if not data:
        raise InvalidPDFError("The uploaded file is empty.")
    if len(data) > MAX_PDF_BYTES:
        raise FileTooLargeError(f"PDF exceeds the limit of {MAX_PDF_BYTES} bytes.")
