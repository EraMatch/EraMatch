"""cv pdfs and interview audio. generated on demand, never committed."""

import array
import io
import random
import shutil
import subprocess
import unicodedata
import wave
from html import escape
from pathlib import Path

from . import people

TOO_LARGE = 200 * 1024 * 1024 + 1  # one byte over the upload limit

LABELS = {
    "en": {"summary": "Summary", "experience": "Experience", "education": "Education", "projects": "Projects",
           "skills": "Skills", "tools": "Tools", "certificates": "Certificates", "languages": "Languages",
           "contact": "Contact", "military": "Military service", "grad": "Graduation project", "present": "present"},
    "ar": {"summary": "نبذة", "experience": "الخبرة العملية", "education": "التعليم", "projects": "مشروعات وأنشطة",
           "skills": "المهارات", "tools": "الأدوات", "certificates": "الشهادات", "languages": "اللغات",
           "contact": "بيانات التواصل", "military": "الموقف من التجنيد", "grad": "مشروع التخرج", "present": "حتى الآن"},
}
AR_MONTHS = ["يناير", "فبراير", "مارس", "أبريل", "مايو", "يونيو", "يوليو", "أغسطس", "سبتمبر", "أكتوبر", "نوفمبر", "ديسمبر"]
EN_MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September",
             "October", "November", "December"]
RLM = "\u200f"
# how an arabic cv writes the titles and the school that the data keeps in english
AR_WORDS = {
    "Talent Acquisition Specialist": "أخصائية استقطاب المواهب", "HR Intern": "متدربة موارد بشرية",
    "BSc Business Administration": "بكالوريوس إدارة الأعمال",
    "American University in Cairo": "الجامعة الأمريكية بالقاهرة",
}
# tried in this order until the page or pages are well filled
SIZES = (11.4, 10.8, 12.0, 10.2, 12.6, 9.6, 13.2, 9.0)


def _is_arabic(value: str) -> bool:
    first = next((c for c in value if c.isalpha()), "")
    return "\u0600" <= first <= "\u06ff"

# one visual design per style: fonts, colours and where things sit
STYLES = {
    "classic": {"font": "serif", "accent": "#1a1a1a", "columns": None, "center": True},
    "sidebar": {"font": "sans-serif", "accent": "#14532d", "columns": "left", "tint": (0.93, 0.95, 0.93)},
    "right_rail": {"font": "sans-serif", "accent": "#1e3a8a", "columns": "right", "rule": True},
    "banner": {"font": "sans-serif", "accent": "#7c2d12", "columns": None, "banner": (0.49, 0.18, 0.07)},
    "timeline": {"font": "serif", "accent": "#0f766e", "columns": None, "dates_left": True},
    "boxed": {"font": "sans-serif", "accent": "#374151", "columns": None, "boxes": True},
    "arabic": {"font": "sans-serif", "accent": "#1e3a8a", "columns": None, "rtl": True},
}


def _date(value: str | None, style: str, position: int, language: str) -> str:
    if value is None:
        return LABELS[language]["present"]
    year, month = value.split("-")
    name = (AR_MONTHS if language == "ar" else EN_MONTHS)[int(month) - 1]
    if language == "ar":
        return f"{name} {year}"
    if style == "mixed":
        style = ("slash", "words", "month")[position % 3]
    return {"slash": f"{month}/{year}", "words": f"{name} {year}", "month": f"{name[:3]} {year}"}[style]


def _text(value: str, rtl: bool) -> str:
    value = escape(value)
    # keep the full stop at the end of the arabic sentence, not glued to a latin word
    return value.replace(".", f"{RLM}.{RLM}") if rtl else value


def _blocks(cv: dict) -> tuple[str, str, str]:
    """header, side and main html."""
    parsed, language = cv["parsed"], "ar" if cv["language"] == "ar" else "en"
    look = STYLES[cv["style"]]
    rtl = bool(look.get("rtl"))
    words = LABELS[language]
    t = lambda value: _text(value, rtl)
    ar = (lambda value: AR_WORDS.get(value, value)) if rtl else (lambda value: value)

    def line(value: str, tag: str = "p") -> str:
        """arabic lines read right to left even inside an english cv."""
        if _is_arabic(value):
            return f"<{tag} dir='rtl' class='ar'>{_text(value, True)}</{tag}>"
        return f"<{tag}>{escape(value)}</{tag}>"

    name = people.ARABIC_NAMES.get(parsed["name"], parsed["name"]) if language == "ar" else parsed["name"]
    head = f"<h1>{escape(name)}</h1><p class='role'>{escape(ar(parsed['headline']))}</p>"
    links = [parsed["email"], parsed["phone"], parsed["location"], parsed["linkedin"].removeprefix("https://")]
    if parsed["github"]:
        links.append(parsed["github"].removeprefix("https://"))

    def section(title: str, body: str) -> str:
        if not body:
            return ""
        return f"<div class='sec'><h2>{words[title]}</h2>{body}</div>"

    jobs = ""
    for n, job in enumerate(parsed["work_history"]):
        when = f"{_date(job['start_date'], cv['dates'], n, language)} - {_date(job['end_date'], cv['dates'], n + 1, language)}"
        if language == "ar":
            when = f"من {_date(job['start_date'], cv['dates'], n, language)} إلى {_date(job['end_date'], cv['dates'], n, language)}"
        if rtl:  # list markers would sit on the wrong side
            bullets = "".join(f"<p class='ar'>• {t(b)}</p>" for b in job["bullets"])
        else:
            bullets = "<ul>" + "".join(line(b, "li") for b in job["bullets"]) + "</ul>"
        title = f"<b>{escape(ar(job['title']))}</b> · {escape(job['company'])}"
        if look.get("dates_left"):
            jobs += f"<p class='when'>{when}</p><p class='job'>{title}</p>{bullets}"
        else:
            jobs += f"<p class='job'>{title}<br><span class='when'>{when}</span></p>{bullets}"
    school = parsed["education"][0]
    education = (f"<p><b>{escape(ar(school['degree']))}</b><br>{escape(ar(school['institution']))}, {school['year']}</p>"
                 f"<p><i>{words['grad']}:</i> {t(parsed['graduation_project'])}</p>")
    projects = "".join(f"<p><b>{escape(p['name'])}</b></p>" + line(p["description"]) for p in parsed["projects"])
    # long addresses break at sensible places in a narrow column
    narrow = lambda x: escape(x).replace("@", "<br>@").replace(".com/", ".com/<br>")
    contact = "<p>" + "<br>".join(narrow(x) for x in links) + "</p>"
    skills = f"<p>{escape(', '.join(parsed['skills']))}</p>"
    tools = f"<p>{escape(', '.join(parsed['tools']))}</p>"
    certificates = "".join(f"<p>{escape(c)}</p>" for c in parsed["certificates"])
    languages = line(parsed["languages"])
    status = parsed["military_service"]
    military = f"<p>{escape(status)}</p>" if status else ""

    main = section("summary", line(parsed["summary"])) + section("experience", jobs) + section("education", education)
    main += section("projects", projects)
    side = (section("skills", skills) + section("tools", tools) + section("certificates", certificates)
            + section("languages", languages) + section("military", military))
    if look["columns"]:
        return head, section("contact", contact) + side, main
    contact_line = f"<p class='contact'>{'  |  '.join(escape(x) for x in links)}</p>"
    if cv["style"] in ("classic", "timeline"):  # skills come before education here
        cut = main.index(f"<div class='sec'><h2>{words['education']}")
        main = main[:cut] + side + main[cut:]
        return head + contact_line, "", main
    return head + contact_line, "", main + side


def _css(cv: dict, size: float) -> str:
    look = STYLES[cv["style"]]
    # the serif face has no arabic comma
    face = "sans-serif" if cv["language"] != "en" else look["font"]
    banner = "#ffffff" if look.get("banner") else look["accent"]
    css = (f"* {{font-family: {face}; font-size: {size}pt; line-height: 1.35; color: #1f1f1f;}}"
           f"h1 {{font-size: 23pt; margin: 0; color: {banner};}} .role {{font-size: 12.5pt; margin: 2px 0; color: {banner};}}"
           f".contact {{font-size: 9pt; margin: 3px 0; color: {'#f3e8e2' if look.get('banner') else '#444444'};}}"
           f"h2 {{font-size: {size + 1.5}pt; margin: {(size - 9) * 3 + 5:.0f}px 0 {size - 6:.0f}px 0; color: {look['accent']}; border-bottom: 1px solid {look['accent']};}}"
           "p {margin: 0 0 5px 0;} ul {margin: 2px 0 8px 0; padding-left: 14px;} li {margin-bottom: 3px;}"
           ".job {margin-top: 5px;} .when {font-size: 9.5pt; color: #666666;} .ar {text-align: right;}")
    if look.get("center"):
        css += "h1, .role, .contact {text-align: center;} h2 {text-transform: uppercase; font-size: 11pt;}"
    if look.get("boxes"):
        css += f"h2 {{background-color: #e8eaee; border-bottom: none; padding: 3px 6px;}}"
    if look.get("dates_left"):
        css += f".when {{color: {look['accent']}; margin: 7px 0 0 0; font-weight: bold;}} .job {{margin-top: 0;}}"
    if look.get("rtl"):
        css += "body, h1, h2, p {direction: rtl; text-align: right;}"
    return css


def _render(cv: dict, size: float):
    """flow the cv over as many pages as it needs; returns the bytes and how full the last one is."""
    import fitz

    look = STYLES[cv["style"]]
    head, side, main = _blocks(cv)
    css = _css(cv, size)
    wrap = (lambda body: f'<body dir="rtl">{body}</body>') if look.get("rtl") else (lambda body: body)
    page_box = fitz.paper_rect("a4")
    out = io.BytesIO()
    writer = fitz.DocumentWriter(out)
    story = fitz.Story(wrap(main), user_css=css)
    columns = look["columns"]
    head_bottom, more, number, used = 40, True, 0, 0.0
    while more and number < 4:
        device = writer.begin_page(page_box)
        top = 46
        if number == 0:
            header = fitz.Story(wrap(head), user_css=css)
            _, filled = header.place(fitz.Rect(44, 34, 551, 180))
            header.draw(device)
            head_bottom = filled[3]
            top = head_bottom + (22 if look.get("banner") else 8)
        if columns:
            side_box = fitz.Rect(36, top, 188, 806) if columns == "left" else fitz.Rect(414, top, 559, 806)
            main_box = fitz.Rect(210, top, 555, 800) if columns == "left" else fitz.Rect(40, top, 394, 800)
            if number == 0:
                rail = fitz.Story(wrap(side), user_css=css + f"* {{font-size: {size - 1.5}pt;}}")
                rail.place(side_box)
                rail.draw(device)
        else:
            main_box = fitz.Rect(52, top, 543, 798)
        more, filled = story.place(main_box)
        story.draw(device)
        used = (filled[3] - main_box.y0) / main_box.height
        writer.end_page()
        number += 1
    writer.close()
    return out.getvalue(), number, used, head_bottom


def _stranded_heading(data: bytes, cv: dict) -> bool:
    """a section title left alone at the foot of a page."""
    import fitz

    if cv["language"] == "ar" or STYLES[cv["style"]]["columns"]:
        return False
    doc = fitz.open("pdf", data)
    titles = {w.lower() for w in LABELS["en"].values()}
    for number in range(len(doc) - 1):
        text = unicodedata.normalize("NFKC", doc[number].get_text())  # "fi" comes back as one glyph
        lines = [line.strip() for line in text.splitlines() if line.strip()]
        if lines and lines[-1].lower() in titles:
            return True
    return False


def cv_pdf(cv: dict, layout: str | None = None) -> bytes:
    """render one cv in its own design, on one or two well filled pages."""
    import fitz

    look = STYLES[cv["style"]]
    page_box = fitz.paper_rect("a4")
    best = None
    for size in SIZES:
        data, pages, used, head_bottom = _render(cv, size)
        if _stranded_heading(data, cv):
            continue
        if pages <= 2 and (best is None or used > best[2]):
            best = (data, pages, used, head_bottom)
        if (pages == 1 and used >= 0.65) or (pages == 2 and used >= 0.45):
            best = (data, pages, used, head_bottom)
            break
    data, _, _, head_bottom = best
    doc = fitz.open("pdf", data)
    first = doc[0]
    if look.get("banner"):
        first.draw_rect(fitz.Rect(0, 0, page_box.width, head_bottom + 10), color=None, fill=look["banner"], overlay=False)
    if look.get("tint"):
        for page in doc:
            top = head_bottom + 6 if page.number == 0 else 30
            page.draw_rect(fitz.Rect(24, top, 198, 818), color=None, fill=look["tint"], overlay=False)
    if look.get("rule"):
        first.draw_line((404, head_bottom + 14), (404, 806), color=(0.12, 0.23, 0.54), width=0.8)
    if (layout or ("scanned" if cv["scanned"] else None)) == "scanned":
        doc = _scan(doc, cv["parsed"]["email"])
    doc.set_metadata({})
    return doc.tobytes(garbage=3, deflate=True, no_new_id=True)


def _scan(doc, seed: str):
    """turn text pages into slightly crooked, speckled pictures of them."""
    import fitz
    from PIL import Image

    rng = random.Random(seed)
    scanned = fitz.open()
    for source in doc:
        picture = source.get_pixmap(dpi=110, colorspace=fitz.csGRAY)
        image = Image.frombytes("L", (picture.width, picture.height), picture.samples)
        image = image.rotate(rng.uniform(-1.2, 1.2), fillcolor=255, resample=Image.BICUBIC)
        pixels = image.load()
        for _ in range(image.width * image.height // 400):
            pixels[rng.randrange(image.width), rng.randrange(image.height)] = rng.randrange(60, 200)
        out = io.BytesIO()
        image.save(out, "JPEG", quality=60)
        page = scanned.new_page()
        page.insert_image(page.rect, stream=out.getvalue())
    return scanned


def write_cvs(ds, out: Path) -> int:
    """story cvs plus the broken uploads."""
    folder = out / "cv"
    folder.mkdir(parents=True, exist_ok=True)
    count = 0
    for cv in ds.cvs:
        if cv["story"]:
            (folder / Path(cv["path"]).name).write_bytes(cv_pdf(cv))
            count += 1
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
