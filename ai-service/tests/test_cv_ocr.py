"""text pages are not sent to ocr, and a bad file is an error with a reason."""
import os
import sys
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from routers import cv_parsing  # noqa: E402
from services import ocr  # noqa: E402

LONG = "Backend engineer with five years of Python"


def fake(monkeypatch, pages, error=None):
    """pages: {number: native text}. records what was sent to ocr."""
    asked = []

    class LiteParse:
        def __init__(self, **options):
            self.options = options

        def parse(self, path):
            if error:
                raise ValueError(error)
            if "target_pages" in self.options:
                asked.append((self.options["ocr_backend"], self.options["target_pages"]))
                numbers = map(int, self.options["target_pages"].split(","))
                found = {n: f"scanned page {n}, read by ocr engine" for n in numbers}
            else:
                found = pages
            return SimpleNamespace(pages=[SimpleNamespace(page_num=n, markdown=t, text=t) for n, t in found.items()])

    models = SimpleNamespace(pull=lambda *a, **k: None)
    monkeypatch.setitem(sys.modules, "liteparse", SimpleNamespace(LiteParse=LiteParse, models=models))
    return asked


def test_only_pages_without_text_go_to_ocr(monkeypatch):
    asked = fake(monkeypatch, {1: LONG, 2: "", 3: " 3 "})
    result = ocr.extract_text("cv.pdf", "ocria-nano")
    assert asked == [("ocria-nano", "2,3")]
    assert result["ocr_pages"] == [2, 3]
    assert result["text"].startswith(LONG) and "scanned page 3" in result["text"]


def test_text_pdf_never_runs_ocr(monkeypatch):
    asked = fake(monkeypatch, {1: LONG})
    assert ocr.extract_text("cv.pdf", "ocria-nano")["ocr_pages"] == []
    assert asked == []


def test_damaged_file_is_a_422_with_a_reason(monkeypatch):
    fake(monkeypatch, {}, error="invalid PDF format")
    app = FastAPI()
    app.include_router(cv_parsing.router, prefix="/cv-parsing")
    response = TestClient(app).post("/cv-parsing/extract-text", files={"file": ("cv.pdf", b"junk")})
    assert response.status_code == 422
    assert "damaged" in response.json()["detail"]


def test_engine_names_from_the_settings_page(monkeypatch):
    asked = fake(monkeypatch, {1: LONG, 2: ""})
    ocr.extract_text("cv.pdf", "ocria_nano")
    assert ocr.extract_text("cv.pdf", "none")["ocr_pages"] == []
    assert asked == [("ocria-nano", "2")]


def test_a_dropped_contact_line_is_put_back(monkeypatch):
    plain = f"  Mona Adel\n  mona@example.com | +20 100 000 1795\n\nSKILLS          ABOUT ME\nPython, SQL     {LONG}"
    markdown = f"# Mona Adel\n\n## SKILLS\n\nPython, **SQL**\n\n## ABOUT ME\n\n{LONG}"
    page = SimpleNamespace(page_num=1, markdown=markdown, text=plain)
    fake(monkeypatch, {})
    monkeypatch.setattr(sys.modules["liteparse"].LiteParse, "parse", lambda self, path: SimpleNamespace(pages=[page]))
    assert ocr.extract_text("cv.pdf", "none")["text"] == f"mona@example.com\n+20 100 000 1795\n\n{markdown}"
