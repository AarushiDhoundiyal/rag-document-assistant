import pytest

from app.services.text_cleaner import clean_text


@pytest.mark.parametrize(
    "raw, expected",
    [
        pytest.param("", "", id="empty"),
        pytest.param("  Notes  ", "Notes", id="single-line-padding"),
        pytest.param("    return 42  ", "    return 42", id="indented-fragment"),
        pytest.param(" \t\r\n \u00a0\n", "", id="blank"),
        pytest.param("A\r\nB\rC\nD", "A\nB\nC\nD", id="line-endings"),
        pytest.param("\n \nA   \t\nB  \n\n", "A\nB", id="outer-whitespace"),
        pytest.param("A\n \n\n\nB", "A\n\nB", id="excess-blank-lines"),
        pytest.param("A\nB\n\nC\n\nD", "A\nB\n\nC\n\nD", id="paragraphs"),
        pytest.param("Page\u00a03", "Page 3", id="nonbreaking-space"),
        pytest.param("\x00A\x07B\x7f", "AB", id="controls"),
        pytest.param("Cafe\u0301 — नमस्ते!", "Café — नमस्ते!", id="unicode"),
        pytest.param("“A/B”, 3.14?! (x-y)…", "“A/B”, 3.14?! (x-y)…", id="punctuation"),
        pytest.param("∑ x² ≤ α × β ≠ 0.", "∑ x² ≤ α × β ≠ 0.", id="math"),
        pytest.param("oper-\nating CPU-\nbound", "oper-\nating CPU-\nbound", id="hyphens"),
        pytest.param("    if ok:\r\n        run()\t \r\n", "    if ok:\n        run()", id="code"),
        pytest.param("\tprint('A  B')", "\tprint('A  B')", id="tab-and-literal"),
        pytest.param("OS     12\nDBMS   10", "OS     12\nDBMS   10", id="columns"),
    ],
)
def test_clean_text(raw: str, expected: str) -> None:
    cleaned = clean_text(raw)
    assert cleaned == expected
    assert clean_text(cleaned) == cleaned
