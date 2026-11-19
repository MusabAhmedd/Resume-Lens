import re
from dataclasses import dataclass

from app.config import BLEND_WEIGHTS, OVERALL_WEIGHTS
from app.schemas import SubScores
from app.services.parser import ParsedDocument
from app.services.sections import Sections

CORE_HEADINGS = {"summary", "experience", "education", "skills", "projects"}
ACTION = frozenset(
    "achieved analyzed built cleaned collaborated coordinated created decreased delivered deployed "
    "designed detected developed documented facilitated improved implemented increased launched led "
    "maintained managed mentored migrated optimized organized planned produced published reduced "
    "refactored researched resolved reviewed shipped simplified tested trained updated validated wrote".split()
)
NUMBER = re.compile(r"(?<!\w)\d+(?:[.,]\d+)?")


@dataclass(frozen=True)
class RuleResult:
    subscores: SubScores
    structure_checks: dict[str, int]
    ats_issues: list[str]


def _consistent_dates(sections: Sections) -> bool:
    dates = [
        date
        for experience in sections.profile.experience
        for date in (experience.start, experience.end)
        if date and date.casefold() not in {"present", "current"}
    ]
    formats = {
        "month name"
        if " " in date
        else "hyphen"
        if "-" in date
        else "slash"
        if "/" in date
        else "year"
        for date in dates
    }
    return len(dates) > 1 and len(formats) == 1


def _rounded(numerator: int, denominator: int) -> int:
    return (2 * numerator + denominator) // (2 * denominator)


def score_rules(document: ParsedDocument, sections: Sections) -> RuleResult:
    profile = sections.profile
    channels = int(bool(profile.email)) + int(bool(profile.phone))
    core_count = len(sections.headings & CORE_HEADINGS)
    experience = [line for entry in profile.experience for line in entry.bullets]
    projects = [line for project in profile.projects for line in project.bullets]
    bullets = experience + projects
    date_ok = _consistent_dates(sections)
    checks = {
        "contact": 10 if channels == 2 else 0,
        "length": 10 if document.pages is not None and 1 <= document.pages <= 2 else 0,
        "headings": 10 if core_count >= 3 else 0,
        "date_format": 5 if date_ok else 0,
    }
    structure = sum(checks.values()) + 10 * core_count + 15 * bool(bullets)
    if document.pages is None:
        # Exclude the unknown DOCX page check; it is not a failed check.
        structure = _rounded(structure * 100, 90)
    verbs = sum(
        line.split(maxsplit=1)[0].casefold().strip(",;:") in ACTION
        for line in bullets
        if line.split()
    )
    quantified = sum(bool(NUMBER.search(line)) for line in bullets)
    impact = _rounded(50 * (verbs + quantified), len(bullets)) if bullets else 0
    content = (
        15 * bool(profile.summary)
        + 25 * bool(experience)
        + 20 * bool(profile.education)
        + 20 * bool(projects)
        + 10 * bool(profile.skills)
        + 10 * date_ok
    )
    distinct = len({skill.casefold() for skill in profile.skills})
    skills = (
        15 * min(distinct, 4)
        + 25 * bool(profile.skills and bullets)
        + 15 * ("skills" in sections.headings)
    )
    ats = 20 * channels + 10 * core_count + 10 * (not document.has_tables)
    issues = []
    if channels < 2:
        issues.append("Add an email address and phone number in a plain-text contact block.")
    if core_count < 3:
        issues.append("Use conventional headings to help automated parsers identify sections.")
    if document.has_tables:
        issues.append(
            "Tables can affect reading order. Consider a single-column plain-text layout."
        )
    return RuleResult(
        SubScores(content=content, structure=structure, skills=skills, impact=impact, ats=ats),
        checks,
        issues,
    )


def combine_scores(rules: SubScores, judgments: dict[str, int]) -> tuple[int, SubScores]:
    checked = SubScores.model_validate(rules.model_dump() | judgments)
    values = {
        key: _rounded(getattr(rules, key) * rw + getattr(checked, key) * jw, 100)
        for key, (rw, jw) in BLEND_WEIGHTS.items()
    }
    overall = _rounded(sum(values[key] * weight for key, weight in OVERALL_WEIGHTS.items()), 100)
    return overall, SubScores.model_validate(values)
