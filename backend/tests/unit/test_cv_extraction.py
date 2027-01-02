"""text pages are read here, scanned pages go to ocr, bad files show as failed."""
import uuid

import fitz
import pytest

from app.models import CVIngestionJob
from app.services.cv_ingestion import apply_failures, with_failures
from worker.tasks import cv_parsing as task

ENGLISH = "Sara Hassan, backend engineer. Python, PostgreSQL and Docker for three years."


def pdf(path, *pages):
    """pages are lists of (x, text); an empty page stands for a scan."""
    doc = fitz.open()
    for blocks in pages:
        page = doc.new_page()
        for x, html in blocks:
            page.insert_htmlbox(fitz.Rect(x, 50, x + 230, 700), html)
    doc.save(path)
    return str(path)


def no_ai(*args, **kwargs):
    pytest.fail("ocr was not needed")


@pytest.mark.parametrize(
    "blocks,expected",
    [
        ([(50, ENGLISH)], ["Sara Hassan"]),
        ([(40, "Skills: Python, PostgreSQL"), (320, "Experience: backend engineer at Acme")], ["Skills", "Acme"]),
        ([(50, '<p dir="rtl">سارة حسن مهندسة برمجيات في القاهرة ولديها خبرة ثلاث سنوات</p>')], ["برمجيات", "سنوات"]),
    ],
    ids=["text", "two-column", "arabic"],
)
def test_pages_with_text_do_not_call_ocr(tmp_path, monkeypatch, blocks, expected):
    monkeypatch.setattr(task.requests, "post", no_ai)
    text = task.extract_text_from_pdf(pdf(tmp_path / "cv.pdf", blocks))
    assert all(word in text for word in expected), text


def test_scanned_page_is_read_by_the_ai_service(tmp_path, monkeypatch):
    sent = []

    class Reply:
        status_code = 200

        def raise_for_status(self):
            pass

        def json(self):
            return {"text": "read by ocr"}

    monkeypatch.setattr(task.requests, "post", lambda url, **kw: sent.append((url, kw["headers"])) or Reply())
    monkeypatch.setattr(task, "ai_service_headers", lambda org: {"X-Organization-Id": org})
    assert task.extract_text_from_pdf(pdf(tmp_path / "cv.pdf", []), "org") == "read by ocr"
    assert sent[0][0].endswith("/cv-parsing/extract-text")
    assert sent[0][1]["X-Organization-Id"] == "org"


def test_damaged_file_is_reported_not_skipped(tmp_path, monkeypatch):
    path = tmp_path / "abc_broken.pdf"
    path.write_bytes(b"%PDF-1.4 garbage" * 20)
    failures = []
    monkeypatch.setattr(task, "_mark_failed", lambda *args: failures.append(args))
    monkeypatch.setattr(task.requests, "post", no_ai)
    try:
        task.extract_and_parse_cv.run(str(path), "org", "position", "pdf_upload", "job")
    except Exception:
        pytest.fail("a damaged file should end as failed")
    assert failures and "damaged" in failures[0][3]


def test_failed_file_replaces_its_staged_entry_and_fails_the_job():
    job = CVIngestionJob(organization_id=uuid.uuid4(), position_id=uuid.uuid4(), source_type="pdf_upload",
                         status="completed", processing_log=[{"status": "staged", "file": "a.pdf"}])
    job.processing_log = with_failures(job.processing_log, [{"status": "failed", "file": "a.pdf", "reason": "damaged"}])
    apply_failures(job)
    assert (job.status, job.error_message) == ("failed", "a.pdf: damaged")
    assert len(job.processing_log) == 1
