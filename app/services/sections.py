import re
from dataclasses import dataclass

from app.schemas import Education, Experience, Project, ResumeProfile

ALIASES = {
    "contact": ("contact", "contact information"),
    "summary": ("summary", "professional summary", "profile", "about me", "objective"),
    "experience": (
        "experience",
        "work experience",
        "employment",
        "professional experience",
        "career history",
        "employment history",
        "work history",
        "relevant experience",
        "internships",
    ),
    "education": (
        "education",
        "academic background",
        "academic qualifications",
        "educational background",
    ),
    "projects": (
        "projects",
        "personal projects",
        "selected projects",
        "ai / ml projects",
        "ml projects",
        "ai projects",
        "hardware project",
        "hardware projects",
    ),
    "skills": (
        "skills",
        "technical skills",
        "core competencies",
        "skills and tools",
        "technologies",
        "programming languages",
        "web development",
        "embedded & computer vision",
        "ai / ml engineering",
    ),
    "certifications": (
        "certifications",
        "certification",
        "certificates",
        "licenses and certifications",
        "licenses & certifications",
    ),
}
HEADINGS = {alias: key for key, aliases in ALIASES.items() for alias in aliases}
EMAIL = re.compile(r"[\w.+-]+@[\w.-]+\.[a-z]{2,}", re.I)
# Require phone-like grouping so date ranges such as "2023 - 2024" are not redacted/contact data.
PHONE = re.compile(
    r"(?<![\w])(?:\+?\d{1,3}[\s.-]?)?(?:\(\d{2,4}\)|\d{2,4})[\s.-]?\d{3,4}[\s.-]?\d{4}(?![\w])"
)
BULLET = re.compile(r"^(?:[-*•‣▪●◦▫–—·›»]|\d+[.)])\s+")
MONTH = r"(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|Jul(?:y)?|Aug(?:ust)?|Sep(?:t(?:ember)?)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)"
DATE_TEXT = rf"(?:{MONTH}\.?\s+)?(?:19|20)\d{{2}}(?:[-/](?:0[1-9]|1[0-2]))?|present|current"
DATE = re.compile(rf"\b(?:{DATE_TEXT})\b", re.I)
DATE_LINE = re.compile(rf"(?:{DATE_TEXT})(?:\s*(?:[–—-]|to)\s*(?:{DATE_TEXT}))?", re.I)
YEAR = re.compile(r"\b(?:19|20)\d{2}\b")
ROLE = re.compile(
    r"\b(?:intern|internship|engineer|developer|analyst|assistant|manager|designer|coordinator|lead|associate|specialist|consultant|researcher|volunteer|technician|officer)\b",
    re.I,
)
INSTITUTION = re.compile(r"\b(?:university|college|institute|school|academy|polytechnic)\b", re.I)
DEGREE = re.compile(
    r"^(?:b[\s.]?s\.?|m[\s.]?s\.?|b[\s.]?a\.?|m[\s.]?a\.?|bsc|msc|btech|mba|ph\.?d\.?|bachelor|master|associate|diploma)(?:\b|\s)",
    re.I,
)
# Lines like "Tech: ...", "Link: ...", "Stack: ...", "Tools: ..." are metadata labels,
# not bullets or section headings.
LABEL_LINE = re.compile(r"^(?:tech|stack|tools|link|github|website|portfolio):\s*", re.I)


@dataclass(frozen=True)
class Sections:
    profile: ResumeProfile
    headings: frozenset[str]
    blocks: dict[str, list[str]]


def _header_parts(line: str) -> list[str]:
    return [
        piece.strip() for piece in re.split(r"\s*\|\s*|\s+[–—]\s+|\s+@\s+", line) if piece.strip()
    ]


def _entries(lines: list[str], *, roles: bool = False) -> list[tuple[list[str], list[str]]]:
    entries: list[tuple[list[str], list[str]]] = []
    for index, line in enumerate(lines):
        if BULLET.match(line):
            stripped = BULLET.sub("", line)
            if LABEL_LINE.match(stripped):
                # Label line like "Tech: ..." is metadata, not a bullet.
                if entries:
                    entries[-1][0].append(stripped)
                continue
            if not entries:
                entries.append(([], []))
            entries[-1][1].append(stripped)
            continue
        if not entries:
            entries.append(([line], []))
            continue
        headers, bullets = entries[-1]
        next_line = lines[index + 1] if index + 1 < len(lines) else ""
        dated = bool(DATE_LINE.fullmatch(line))
        boundary = (
            len(_header_parts(line)) > 1
            and (not roles or bool(ROLE.search(line)) or bool(DATE.search(line)))
        ) or (
            roles
            and bool(ROLE.search(line))
            and len(line.split()) <= 7
            and (
                bool(DATE_LINE.fullmatch(next_line))
                or not BULLET.match(next_line)
                and bool(next_line)
                and not line.endswith(".")
            )
        )
        new_project = (
            not roles
            and (bool(BULLET.match(next_line)) or LABEL_LINE.match(next_line))
            and 1 <= len(line.split()) <= 7
            and not line.endswith((".", ",", ";"))
            and all(w[:1].isupper() for w in line.split())
        )
        if bullets:
            if boundary or new_project:
                entries.append(([line], []))
            elif LABEL_LINE.match(line):
                # Label lines like "Tech: ..." are metadata, not bullets.
                # Append to the current entry's headers instead of starting a new one.
                headers.append(line)
            elif dated and roles and not any(DATE.search(header) for header in headers):
                headers.append(line)
            else:
                bullets[-1] += " " + line
        elif dated or (
            roles and len(headers) == 1 and len(_header_parts(headers[0])) == 1 and not boundary
        ):
            headers.append(line)
        elif LABEL_LINE.match(line) and headers:
            # Label line with no bullets yet — attach to existing header.
            headers.append(line)
        else:
            entries.append(([line], []))
    return entries


def _experience(headers: list[str], bullets: list[str]) -> Experience:
    names: list[str] = []
    dates: list[str] = []
    URL_LIKE = re.compile(r"^(?:link:|http|www|github|gitlab|bitbucket)", re.I)
    for header in headers:
        for piece in _header_parts(header):
            if DATE_LINE.fullmatch(piece):
                dates.extend(DATE.findall(piece))
            elif (tail := re.search(r"\(([^()]*)\)\s*$", piece)) and DATE_LINE.fullmatch(tail[1]):
                names.append(piece[: tail.start()].rstrip())
                dates.extend(DATE.findall(tail[1]))
            else:
                names.append(piece)
    # Try to split "Title at Company" or "Title, Company" patterns.
    if len(names) == 1:
        name = names[0]
        for sep in (" at ", " @ ", " | ", ", "):
            if sep in name:
                parts = name.split(sep, 1)
                left, right = parts[0].strip(), parts[1].strip()
                # Don't treat a date fragment or URL as the company name.
                if DATE_LINE.fullmatch(right) or URL_LIKE.match(right):
                    names = [left]
                else:
                    names = [left, right]
                break
    # Filter out URL-like tokens from company names.
    if len(names) > 1 and URL_LIKE.match(names[1]):
        names = [names[0]]
    if len(names) > 1 and ROLE.search(names[1]) and not ROLE.search(names[0]):
        names[0], names[1] = names[1], names[0]
    return Experience(
        title=names[0] if names else "",
        company=names[1] if len(names) > 1 else "",
        start=dates[0] if dates else None,
        end=dates[1] if len(dates) > 1 else None,
        bullets=bullets,
        headers=headers,
    )


def _education_entries(lines: list[str]) -> list[Education]:
    entries: list[Education] = []
    degree = institution = ""
    year = None
    for line in lines:
        line = BULLET.sub("", line)
        if (
            len(_header_parts(line)) > 1
            or DEGREE.search(line)
            and degree
            or INSTITUTION.search(line)
            and institution
        ):
            if degree or institution:
                entries.append(Education(degree=degree, institution=institution, year=year))
            degree = institution = ""
            year = None
        for part in _header_parts(line):
            years = YEAR.findall(part)
            label = re.sub(r"[\s,([]+(?:19|20)\d{2}[])]?$", "", part).strip() if years else part
            if years:
                year = years[-1]
            if DATE_LINE.fullmatch(part):
                continue
            if INSTITUTION.search(label) and not DEGREE.search(label) or degree and not institution:
                institution = label
            elif not degree:
                degree = label
    if degree or institution:
        entries.append(Education(degree=degree, institution=institution, year=year))
    return entries


def _parse_skills(skill_lines: list[str]) -> list[str]:
    """Parse skills lines into clean, deduplicated skill names.

    Splits on :, ;, |, and commas. Strips category labels (everything before the
    first colon). Drops fragments longer than ~4 words or containing sentence
    punctuation (. , ! ?). Deduplicates case-insensitively.
    """
    seen: set[str] = set()
    result: list[str] = []
    for line in skill_lines:
        line = BULLET.sub("", line).strip()
        if not line:
            continue
        # Strip category label: everything before the first colon.
        if ":" in line:
            line = line.split(":", 1)[1]
        for value in re.split(r"[,;|]", line):
            value = value.strip(" \t–—-").strip()
            if not value:
                continue
            # Drop sentence fragments.
            if len(value.split()) > 4:
                continue
            if re.search(r"[.!?]", value):
                continue
            key = value.casefold()
            if key in seen:
                continue
            seen.add(key)
            result.append(value)
    return result


def detect_sections(text: str, additional_headings: dict[str, str] | None = None) -> Sections:
    grounded = {
        phrase: section
        for phrase, section in (additional_headings or {}).items()
        if phrase in text.splitlines()
        and 1 <= len(phrase) <= 64
        and section in ALIASES
        and not BULLET.match(phrase)
        and not any(c.isdigit() for c in phrase)
    }
    blocks: dict[str, list[str]] = {key: [] for key in ALIASES}
    headings: set[str] = set()
    current = "contact"
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        title, colon, body = line.partition(":")
        section = HEADINGS.get(title.strip(" \t–—-").casefold()) or grounded.get(line)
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
    skills = _parse_skills(blocks["skills"])
    profile = ResumeProfile(
        name=name,
        email=email.group() if email else None,
        phone=phone,
        summary=" ".join(blocks["summary"]) or None,
        experience=[
            _experience(header, bullets)
            for header, bullets in _entries(blocks["experience"], roles=True)
        ],
        education=_education_entries(blocks["education"]),
        projects=[
            Project(name=header[0] if header else "", bullets=bullets, headers=header)
            for header, bullets in _entries(blocks["projects"])
        ],
        skills=list(skills),
        certifications=[BULLET.sub("", line) for line in blocks["certifications"]],
    )
    return Sections(profile, frozenset(headings), blocks)
