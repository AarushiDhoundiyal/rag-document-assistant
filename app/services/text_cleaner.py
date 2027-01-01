import re
import unicodedata


def clean_text(text: str) -> str:
    """Normalize one page without reflowing lines or guessing word boundaries."""
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = text.replace("\u00a0", " ")
    # Keep tabs and newlines. Remove stray ASCII controls before composing accents.
    text = re.sub(r"[\x00-\x08\x0b-\x1f\x7f]", "", text)
    text = unicodedata.normalize("NFC", text)

    # Trim line ends, but leave indentation and column spacing intact.
    lines = (line.rstrip() for line in text.split("\n"))
    text = "\n".join(lines).strip("\n")
    # Treat short margins on a single line as padding, not a code block.
    if "\n" not in text and not text.startswith(("    ", "\t")):
        text = text.lstrip(" ")
    return re.sub(r"\n{3,}", "\n\n", text)
