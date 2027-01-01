from app.schemas import DocumentCreate


def test_filename_normalization() -> None:
    data = DocumentCreate(filename="  Study Notes.PdF\t", page_count=1)
    assert data.filename == "Study Notes.PdF"
