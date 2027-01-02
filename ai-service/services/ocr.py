"""
cv text with liteparse. pages that already have text are kept, only the others
are read with ocr (ocria-nano by default, on cpu).
"""
import re
import threading
import unicodedata

ENGINES = ("ocria-nano", "tesseract", "none")
MIN_CHARS = 20  # letters and digits a page needs to count as having text

_lock = threading.Lock()
_pulled = False


class UnreadableFile(Exception):
    """the file itself cannot be read. the message is shown to the recruiter."""


class OcrUnavailable(Exception):
    pass


def _usable(text: str) -> bool:
    return sum(ch.isalnum() for ch in text) >= MIN_CHARS


def _letters(text: str) -> str:
    return "".join(ch for ch in unicodedata.normalize("NFKC", text).lower() if ch.isalnum())


def _page_text(page) -> str:
    """
    the markdown of a page, with the lines it left out on top. liteparse takes the
    first line for a page header and drops it, and that is where the email and phone are.
    """
    if not page.markdown:
        return page.text
    kept = _letters(page.markdown)
    pieces = (piece.strip() for line in page.text.splitlines() for piece in re.split(r"\s{2,}|\s\|\s", line))
    lost = [piece for piece in pieces if len(_letters(piece)) > 3 and _letters(piece) not in kept]
    return "\n".join([*lost, "", page.markdown]) if lost else page.markdown


def _ready(engine: str) -> None:
    """download the model once; liteparse keeps it in its own cache."""
    global _pulled
    if engine != "ocria-nano":
        return
    with _lock:
        if not _pulled:
            from liteparse import models

            try:
                models.pull(engine, quiet=True)
            except Exception as exc:
                raise OcrUnavailable(f"ocr model did not download: {exc}") from exc
            _pulled = True


def extract_text(path: str, engine: str) -> dict:
    from liteparse import LiteParse

    engine = engine.replace("_", "-")  # the settings page says ocria_nano
    if engine not in ENGINES:
        raise OcrUnavailable(f"unknown ocr engine: {engine}")
    try:
        native = LiteParse(ocr_enabled=False, output_format="markdown", quiet=True).parse(path)
    except Exception as exc:
        raise UnreadableFile(f"the file is damaged or protected ({exc})") from exc
    pages = {p.page_num: _page_text(p) for p in native.pages}

    missing = sorted(n for n, text in pages.items() if not _usable(text))
    if engine == "none":
        missing = []
    if missing:
        _ready(engine)
        try:
            scanned = LiteParse(
                ocr_backend=engine,
                target_pages=",".join(map(str, missing)),
                output_format="markdown",
                num_workers=2,
                quiet=True,
            ).parse(path)
        except Exception as exc:
            raise OcrUnavailable(f"ocr failed: {exc}") from exc
        for page in scanned.pages:
            pages[page.page_num] = _page_text(page)

    text = "\n\n".join(pages[n].strip() for n in sorted(pages)).strip()
    text = unicodedata.normalize("NFKC", text)  # arabic presentation forms
    if not _usable(text):
        raise UnreadableFile("no readable text in the file")
    return {"text": text, "pages": len(pages), "ocr_pages": missing, "engine": engine}
