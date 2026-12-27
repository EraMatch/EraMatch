"""cv pdfs and interview audio. generated on demand, never committed."""

import array
import io
import random
import shutil
import subprocess
import wave
from html import escape
from pathlib import Path

from . import people

TOO_LARGE = 200 * 1024 * 1024 + 1  # one byte over the upload limit

LABELS = {
    "en": ("Experience", "Education", "Skills", "Contact", "{start} - {end}", "present"),
    "ar": ("الخبرة العملية", "التعليم", "المهارات", "بيانات التواصل", "من {start} إلى {end}", "الآن"),
}


def _blocks(parsed: dict, language: str):
    experience, education, skills, contact, period, present = LABELS[language]
    name = people.ARABIC_NAMES.get(parsed["name"], parsed["name"]) if language == "ar" else parsed["name"]
    jobs = "".join(
        f"<p><b>{escape(j['title'])}</b>, {escape(j['company'])}<br>"
        f"{period.format(start=j['start_date'], end=j['end_date'] or present)}<br>{escape(j['description'])}</p>"
        for j in parsed["work_history"]
    )
    school = parsed["education"][0]
    head = f"<h1>{escape(name)}</h1>"
    side = (f"<h3>{contact}</h3><p>{parsed['email']}<br>{escape(parsed['location'])}<br>{parsed['github'] or ''}</p>"
            f"<h3>{skills}</h3><p>{escape(', '.join(parsed['skills']))}</p>")
    main = (f"<h3>{experience}</h3>{jobs or '<p>-</p>'}"
            f"<h3>{education}</h3><p>{escape(school['degree'])}<br>{escape(school['institution'])}, {school['year']}</p>")
    return head, side, main


def cv_pdf(parsed: dict, language: str = "en", layout: str = "single") -> bytes:
    import fitz

    head, side, main = _blocks(parsed, language)
    wrap = (lambda body: f'<div dir="rtl">{body}</div>') if language == "ar" else (lambda body: body)
    doc = fitz.open()
    page = doc.new_page()
    if layout == "two_column":
        page.insert_htmlbox(fitz.Rect(40, 30, 555, 100), wrap(head))
        page.insert_htmlbox(fitz.Rect(40, 110, 200, 800), wrap(side))
        page.insert_htmlbox(fitz.Rect(220, 110, 555, 800), wrap(main))
    else:
        page.insert_htmlbox(fitz.Rect(50, 40, 545, 800), wrap(head + side + main))
    if layout == "scanned":
        doc = _scan(doc, parsed["email"])
    doc.set_metadata({})
    return doc.tobytes(garbage=3, deflate=True, no_new_id=True)


def _scan(doc, seed: str):
    """turn a text page into a slightly crooked, speckled picture of one."""
    import fitz
    from PIL import Image

    picture = doc[0].get_pixmap(dpi=110, colorspace=fitz.csGRAY)
    image = Image.frombytes("L", (picture.width, picture.height), picture.samples)
    rng = random.Random(seed)
    image = image.rotate(rng.uniform(-1.2, 1.2), fillcolor=255, resample=Image.BICUBIC)
    pixels = image.load()
    for _ in range(image.width * image.height // 400):
        pixels[rng.randrange(image.width), rng.randrange(image.height)] = rng.randrange(60, 200)
    out = io.BytesIO()
    image.save(out, "JPEG", quality=60)
    scanned = fitz.open()
    page = scanned.new_page()
    page.insert_image(page.rect, stream=out.getvalue())
    return scanned


def write_cvs(ds, out: Path) -> int:
    """story cvs in every layout and language, plus the broken uploads."""
    folder = out / "cv"
    folder.mkdir(parents=True, exist_ok=True)
    count = 0
    for cv in ds.cvs:
        if not cv["story"]:
            continue
        name = Path(cv["path"]).name
        layout = {"mixed_language": "single", "strong": "two_column", "weak": "scanned"}.get(cv["story"], cv["layout"])
        (folder / name).write_bytes(cv_pdf(cv["parsed"], cv["language"], layout))
        count += 1
        if cv["story"] == "strong":
            (folder / f"ar-{name}").write_bytes(cv_pdf(cv["parsed"], "ar", "single"))
    broken = out / "cv_invalid"
    broken.mkdir(exist_ok=True)
    sample = next(folder.glob("*.pdf"), None)
    (broken / "empty.pdf").write_bytes(b"")
    (broken / "damaged.pdf").write_bytes(sample.read_bytes()[:400] if sample else b"%PDF-1.7\n%broken")
    with open(broken / "too_large.pdf", "wb") as handle:
        handle.write(b"%PDF-1.7\n")
        handle.truncate(TOO_LARGE)  # sparse, takes no real disk space
    return count


def _samples(path: Path) -> array.array:
    with wave.open(str(path)) as handle:
        return array.array("h", handle.readframes(handle.getnframes()))


def _save(path: Path, samples: array.array) -> None:
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(16000)
        handle.writeframes(samples.tobytes())


def write_audio(ds, out: Path) -> int:
    """short clips for the story interviews, spoken with macos `say`."""
    say = shutil.which("say")
    folder = out / "audio"
    folder.mkdir(parents=True, exist_ok=True)
    stories = {r["application_id"]: r["story"] for r in ds.records if r["story"]}
    sessions = {s["session_id"]: stories.get(str(s["application_id"])) for s in ds.rows.get("ongoing_interviews", [])}
    count = 0
    for row in ds.rows.get("interview_responses", []):
        story = sessions.get(row["session_id"])
        if not story:
            continue
        path = folder / Path(row["audio_url"]).name
        if story == "silent":
            _save(path, array.array("h", bytes(2 * 16000 * 5)))
        elif say:
            text = (row["transcript"] or "").replace("[unclear]", "")
            subprocess.run([say, "-o", str(path), "--data-format=LEI16@16000", text], check=True, timeout=120)
            if story == "noisy_audio":
                rng = random.Random(path.name)
                _save(path, array.array("h", (max(-32768, min(32767, s // 3 + rng.randint(-6000, 6000))) for s in _samples(path))))
        else:
            continue
        count += 1
    return count
