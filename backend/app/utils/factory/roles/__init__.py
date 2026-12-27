"""one data file per role family: cv sentences, projects, code on github, spoken mistakes."""


def lines(text: str) -> list[str]:
    return [line.strip() for line in text.strip().splitlines() if line.strip()]
