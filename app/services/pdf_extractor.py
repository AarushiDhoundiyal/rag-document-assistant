from dataclasses import dataclass, field

import pymupdf

from app.services.text_cleaner import clean_text


class PDFExtractionError(Exception):
    """Base error for PDF extraction failures."""


class InvalidPDFError(PDFExtractionError):
    """The input is empty, damaged or not a PDF."""


class EncryptedPDFError(PDFExtractionError):
    """Encrypted documents are unsupported, even with an empty user password."""


class PasswordRequiredError(EncryptedPDFError):
    """The document requires a password to open."""


class NoExtractableTextError(PDFExtractionError):
    """No page contains non-whitespace text."""


class PageLimitError(PDFExtractionError):
    """The PDF exceeds the configured page count."""


@dataclass(frozen=True)
class ExtractedPage:
    """One physical page. text and character_count always refer to raw extraction."""

    page_number: int
    text: str
    cleaned_text: str = field(init=False)

    def __post_init__(self) -> None:
        object.__setattr__(self, "cleaned_text", clean_text(self.text))

    @property
    def character_count(self) -> int:
        return len(self.text)

    @property
    def cleaned_character_count(self) -> int:
        return len(self.cleaned_text)


@dataclass(frozen=True)
class ExtractionResult:
    pages: tuple[ExtractedPage, ...]

    @property
    def page_count(self) -> int:
        return len(self.pages)

    @property
    def total_character_count(self) -> int:
        return sum(page.character_count for page in self.pages)

    @property
    def total_cleaned_character_count(self) -> int:
        return sum(page.cleaned_character_count for page in self.pages)


def extract_pdf(pdf_bytes: bytes, max_pages: int | None = None) -> ExtractionResult:
    """Keep raw and cleaned text for every page, including blank pages."""
    if not pdf_bytes:
        raise InvalidPDFError("PDF input is empty.")

    try:
        with pymupdf.open(stream=pdf_bytes) as document:
            if not document.is_pdf:
                raise InvalidPDFError("Expected a PDF document.")
            if document.needs_pass:
                raise PasswordRequiredError("A password is required to open this PDF.")
            if document.metadata.get("encryption"):
                raise EncryptedPDFError("Encrypted PDFs are unsupported.")
            if document.is_repaired:
                raise InvalidPDFError("PDF structure required repair.")
            if max_pages is not None and document.page_count > max_pages:
                raise PageLimitError(f"PDF exceeds the limit of {max_pages} pages.")

            pages = tuple(
                ExtractedPage(number, page.get_text("text"))
                for number, page in enumerate(document, start=1)
            )
    except (pymupdf.FileDataError, pymupdf.mupdf.FzErrorBase) as exc:
        raise InvalidPDFError("Could not read PDF data.") from exc

    if not any(page.cleaned_text for page in pages):
        raise NoExtractableTextError("No extractable text found in this PDF.")

    return ExtractionResult(pages)
