"""turn a story entry or a random plan into one person with a cv."""

from . import catalog, people, stories
from .core import ANCHOR

DATE_STYLES = ("month", "slash", "words", "mixed")
BIOS = [
    "", "", "", "{title} at {firm}.", "{title}. {city}.", "Building things in {city}.", "{city} -> the internet",
    "Software, coffee, football.", "Learning in public.", "I fix what I break.", "Mostly weekend projects.",
    "ex-intern, now {title}", "Open to interesting problems.", "{firm} | opinions are mine",
]


def military(male: bool, location: str, key: str) -> str | None:
    if not male or "Egypt" not in location:
        return None
    return people.MILITARY[sum(map(ord, key)) % len(people.MILITARY)]


def from_story(entry: dict) -> dict:
    cv = stories.CVS[entry["key"]]
    spec = catalog.POSITIONS[entry["position"]]
    thin = entry["github"] == "weak" or entry["key"] == "prompt_injection"
    return {
        **entry, "degree": "BSc Business Administration" if entry["position"] == "hr" else "BSc Computer Science",
        "male": entry["name"].split()[0] not in ("Mariam", "Nourhan", "Salma", "Priya", "Farida", "Elena", "Menna"),
        "skills": spec["skills"][:4] if thin else spec["skills"][:7],
        "tools": spec["bank"]["tools"][:3 if thin else 6], "summary": cv["summary"], "bio": cv["bio"],
        "jobs": cv["jobs"], "projects": cv["projects"], "certificates": cv["certs"], "languages": cv["languages"],
        "graduation_project": cv["grad"], "style": cv["style"], "dates": cv["dates"],
        "cv_language": cv.get("cv_language", "en"),
    }


class Pool:
    """hands out bank sentences. exclusive pools never give the same one twice."""

    def __init__(self, exclusive: bool):
        self.exclusive, self.left = exclusive, {}

    def take(self, rng, family: str, kind: str, count: int) -> list:
        items = catalog.POSITIONS[family]["bank"][kind]
        if not self.exclusive:
            return rng.sample(items, count)
        left = self.left.setdefault((family, kind), rng.sample(items, len(items)))
        if len(left) < count:
            raise ValueError(f"not enough unused {kind} for {family}")
        return [left.pop() for _ in range(count)]


def generated(rng, pool: Pool, family: str, quality: str, abroad: bool | None = None) -> dict:
    spec = catalog.POSITIONS[family]
    abroad = rng.random() < 0.12 if abroad is None else abroad
    if abroad:
        name, male, location, university, languages = rng.choice(people.ABROAD)
    else:
        male = rng.random() < 0.55
        first = rng.choice(people.MALE if male else people.FEMALE)
        name = f"{first} {rng.choice(people.FATHER)} {rng.choice(people.FAMILY)}"
        location, university = rng.choice(people.EGYPT), rng.choice(people.UNIVERSITIES[:9])
        languages = rng.choice(["Arabic (native), English (very good)", "Arabic, English (fluent), French (A2)",
                                "Arabic (native), English (B2)", "Arabic, English (C1), German (A1)"])

    title = spec["title"].split(" (")[0]
    firms = rng.sample(list(people.COMPANIES), 3)
    month = rng.randint(1, 12)

    def work(firm, role, start, end, kind, count):
        product = people.COMPANIES[firm]
        return (firm, role, start, end, [s.format(product=product) for s in pool.take(rng, family, kind, count)])

    if quality == "strong":
        grad = ANCHOR.year - spec["years"] - rng.randint(2, 3)
        moved = f"{ANCHOR.year - rng.randint(1, 2)}-{month:02d}"
        jobs = [work(firms[0], f"Senior {title}", moved, None, "senior", 4),
                work(firms[1], title, f"{grad}-{rng.randint(8, 10):02d}", moved, "senior", 3),
                work(firms[2], f"{title} Intern", f"{grad - 1}-07", f"{grad - 1}-09", "junior", 3)]
    elif quality == "mid":
        grad = ANCHOR.year - spec["years"] - rng.randint(0, 1)
        # some took a while to find the first job
        start = f"{grad + 1}-{rng.randint(1, 4):02d}" if rng.random() < 0.3 else f"{grad}-{rng.randint(8, 11):02d}"
        jobs = [work(firms[0], title, start, None, "senior", 3),
                work(firms[1], f"{title} Intern", f"{grad - 1}-07", f"{grad - 1}-10", "junior", 3)]
    else:
        grad = rng.choice([2024, 2025])
        jobs = [work(firms[0], f"{title} Intern", f"{grad - 1}-07", f"{grad - 1}-09", "junior", 3),
                work(firms[1], "Summer Intern", f"{grad - 2}-07", f"{grad - 2}-09", "junior", 3)]
    size = {"weak": 4, "mid": 6, "strong": 8}[quality]
    bank = spec["bank"]
    github = None
    if family != "hr":
        usual = {"weak": "weak", "mid": "solid", "strong": "strong"}[quality]
        github = rng.choices([usual, None, "private", "empty"], [78, 10, 7, 5])[0]
    degree = {"hr": "BSc Business Administration", "data": "BSc Computers and Information"}.get(
        family, rng.choice(people.DEGREES))
    bio = rng.choice(BIOS).format(title=jobs[0][1], firm=jobs[0][0], city=location.split(",")[0])
    return {
        "org": "busy", "bio": bio, "position": family, "name": name, "male": male, "location": location, "university": university,
        "degree": degree, "grad": grad, "jobs": jobs, "skills": sorted(rng.sample(spec["skills"], size), key=spec["skills"].index),
        "tools": rng.sample(bank["tools"], rng.randint(3, 6)), "summary": pool.take(rng, family, "summaries", 1)[0],
        "projects": pool.take(rng, family, "projects", 2), "certificates": rng.sample(bank["certs"], rng.randint(0, 2)),
        "languages": languages, "graduation_project": pool.take(rng, family, "grad", 1)[0], "github": github,
        "style": rng.choice(["classic", "sidebar", "right_rail", "banner", "timeline", "boxed"]),
        "dates": rng.choice(DATE_STYLES), "cv_language": "en",
    }
