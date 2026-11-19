import re
from dataclasses import dataclass

from app.schemas import Education, Experience, Project, ResumeProfile

ALIASES = {
    "contact": ("contact", "contact information"),
    "summary": ("summary", "professional summary", "profile", "about me", "objective"),
    "experience": ("experience", "work experience", "employment", "professional experience"),
    "education": ("education", "academic background"),
    "projects": ("projects", "personal projects", "selected projects"),
    "skills": ("skills", "technical skills", "core competencies"),
    "certifications": ("certifications", "certificates", "licenses and certifications"),
}
HEADINGS = {alias: key for key, aliases in ALIASES.items() for alias in aliases}
EMAIL = re.compile(r"[\w.+-]+@[\w.-]+\.[a-z]{2,}", re.I)
PHONE = re.compile(r"\+?\d[\d ().-]{6,}\d")
BULLET = re.compile(r"^(?:[-*•‣▪]|\d+[.)])\s+")
DATE = re.compile(r"(?:19|20)\d{2}(?:[-/](?:0[1-9]|1[0-2]))?|present|current", re.I)


@dataclass(frozen=True)
class Sections:
    profile: ResumeProfile
    headings: frozenset[str]
    blocks: dict[str, list[str]]


def _entries(lines: list[str]) -> list[tuple[str, list[str]]]:
    entries: list[tuple[str, list[str]]] = []
    for line in lines:
        if BULLET.match(line):
            if not entries:
                entries.append(("", []))
            entries[-1][1].append(BULLET.sub("", line))
        elif not entries or " | " in line or not entries[-1][1] or not line.endswith("."):
            entries.append((line, []))
        else:
            entries[-1][1].append(line)
    return entries


def _experience(header: str, bullets: list[str]) -> Experience:
    parts = [part.strip() for part in re.split(r"\s*\|\s*", header)]
    dates = DATE.findall(parts[2]) if len(parts) > 2 else []
    return Experience(
        title=parts[0],
        company=parts[1] if len(parts) > 1 else "",
        start=dates[0] if dates else None,
        end=dates[1] if len(dates) > 1 else None,
        bullets=bullets,
    )


def _education(line: str) -> Education:
    parts = [part.strip() for part in line.split("|")]
    years = re.findall(r"\b(?:19|20)\d{2}\b", parts[-1])
    return Education(
        degree=parts[0],
        institution=parts[1] if len(parts) > 1 else "",
        year=years[-1] if years else None,
    )


def detect_sections(text: str, additional_headings: dict[str, str] | None = None) -> Sections:
    grounded = {
        phrase: section
        for phrase, section in (additional_headings or {}).items()
        if phrase in text.splitlines()
        and 1 <= len(phrase) <= 64
        and section in ALIASES
        and not BULLET.match(phrase)
        and not any(c.isdigit() for c in phrase)
        and all(c.isalpha() or c in " &/-" for c in phrase)
    }
    blocks: dict[str, list[str]] = {key: [] for key in ALIASES}
    headings: set[str] = set()
    current = "contact"
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        title, colon, body = line.partition(":")
        section = HEADINGS.get(title.strip().casefold()) or grounded.get(line)
        if section:
            current = section
            headings.add(current)
            if colon and body.strip():
                blocks[current].append(body.strip())
        else:
            blocks[current].append(line)
    contact = "\n".join(blocks["contact"])
    email = EMAIL.search(contact)
    phone = next(
        (
            m.group().strip()
            for m in PHONE.finditer(contact)
            if 8 <= sum(c.isdigit() for c in m.group()) <= 15
        ),
        None,
    )
    candidate = next(iter(blocks["contact"]), "")
    name = (
        candidate
        if 1 < len(candidate.split()) <= 6 and "@" not in candidate and not PHONE.search(candidate)
        else None
    )
    skills = dict.fromkeys(
        value.strip()
        for line in blocks["skills"]
        for value in re.split(r"[,;|]", BULLET.sub("", line))
        if value.strip()
    )
    profile = ResumeProfile(
        name=name,
        email=email.group() if email else None,
        phone=phone,
        summary=" ".join(blocks["summary"]) or None,
        experience=[
            _experience(header, bullets) for header, bullets in _entries(blocks["experience"])
        ],
        education=[_education(line) for line in blocks["education"]],
        projects=[
            Project(name=header, bullets=bullets)
            for header, bullets in _entries(blocks["projects"])
        ],
        skills=list(skills),
        certifications=[BULLET.sub("", line) for line in blocks["certifications"]],
    )
    return Sections(profile, frozenset(headings), blocks)
