import pymupdf
import pytest

from app.services.pdf_extractor import (
    InvalidPDFError,
    NoExtractableTextError,
    PasswordRequiredError,
    extract_pdf,
)
from tests.pdf_samples import make_pdf


def test_single_page() -> None:
    result = extract_pdf(make_pdf("Café"))
    assert result.page_count == 1
    page = result.pages[0]
    assert page.page_number == 1
    assert page.text == "Café\n"
    assert page.character_count == result.total_character_count == 5


def test_multiple_pages() -> None:
    result = extract_pdf(make_pdf("OS", "DBMS"))
    assert result.page_count == 2
    assert [page.text for page in result.pages] == ["OS\n", "DBMS\n"]
    assert [page.character_count for page in result.pages] == [3, 5]
    assert result.total_character_count == 8


def test_raw_and_cleaned_pages_keep_the_same_metadata() -> None:
    result = extract_pdf(make_pdf("Café", "", "DBMS"))
    assert result.page_count == 3
    assert [page.page_number for page in result.pages] == [1, 2, 3]
    assert [page.text for page in result.pages] == ["Café\n", "", "DBMS\n"]
    assert [page.cleaned_text for page in result.pages] == ["Café", "", "DBMS"]
    assert [page.character_count for page in result.pages] == [5, 0, 5]
    assert [page.cleaned_character_count for page in result.pages] == [4, 0, 4]
    assert result.total_character_count == 10
    assert result.total_cleaned_character_count == 8


def test_blank_pages_keep_their_positions() -> None:
    result = extract_pdf(make_pdf("", "A", "", "B", ""))
    assert result.page_count == 5
    assert [page.page_number for page in result.pages] == [1, 2, 3, 4, 5]
    assert [page.text for page in result.pages] == ["", "A\n", "", "B\n", ""]
    assert [page.character_count for page in result.pages] == [0, 2, 0, 2, 0]
    assert result.total_character_count == 4


def test_empty_input() -> None:
    with pytest.raises(InvalidPDFError, match="empty"):
        extract_pdf(b"")


def test_invalid_bytes() -> None:
    with pytest.raises(InvalidPDFError):
        extract_pdf(b"not a document")


def test_non_pdf_format() -> None:
    image = pymupdf.Pixmap(pymupdf.csRGB, (0, 0, 8, 8), False)
    image.clear_with(255)
    with pytest.raises(InvalidPDFError, match="Expected a PDF"):
        extract_pdf(image.tobytes("png"))


def test_truncated_pdf() -> None:
    with pytest.raises(InvalidPDFError):
        extract_pdf(make_pdf("Notes")[:80])


def test_automatically_repaired_pdf() -> None:
    data = make_pdf("Notes")
    with pytest.raises(InvalidPDFError, match="repair"):
        extract_pdf(data[:data.index(b"xref")])


def test_password_required() -> None:
    with pytest.raises(PasswordRequiredError):
        extract_pdf(make_pdf("Private", encrypted=True))


@pytest.mark.parametrize("texts", [("", ""), ("   ",)])
def test_no_extractable_text(texts: tuple[str, ...]) -> None:
    with pytest.raises(NoExtractableTextError):
        extract_pdf(make_pdf(*texts))


def test_image_only_pdf() -> None:
    # Rasterize real text so the new PDF has visible words but no text layer.
    with pymupdf.open(stream=make_pdf("Scanned notes")) as source:
        image = source[0].get_pixmap()
    with pymupdf.open() as scan:
        page = scan.new_page()
        page.insert_image(page.rect, pixmap=image)
        data = scan.tobytes()
    with pytest.raises(NoExtractableTextError):
        extract_pdf(data)
