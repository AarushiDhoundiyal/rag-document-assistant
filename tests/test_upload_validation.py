import pytest

from app.services.upload import InvalidFilenameError, validate_upload


def test_filename_normalization() -> None:
    assert validate_upload("  Study Notes.PdF\t", "application/pdf") == "Study Notes.PdF"


@pytest.mark.parametrize("filename", [None, "", "   ", ".pdf"])
def test_missing_filename(filename: str | None) -> None:
    with pytest.raises(InvalidFilenameError):
        validate_upload(filename, "application/pdf")
