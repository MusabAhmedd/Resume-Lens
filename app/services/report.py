import re
import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from threading import Lock, Timer
from typing import Literal, Protocol
from uuid import uuid4

from app.schemas import JDMatch, Report, SkillGroups, Suggestion
from app.services.chains import Review, redact_contacts
from app.services.parser import ParsedDocument
from app.services.rubric import ACTION, NUMBER, combine_scores, score_rules
from app.services.sections import detect_sections

SAMPLES = Path(__file__).resolve().parents[2] / "data" / "sample"
MODE = Literal["sample", "rules", "ai", "partial"]
TOOLS = {"git", "docker", "excel", "pytest", "pandas", "power bi", "tableau", "figma", "github"}
SOFT = {"communication", "teamwork", "leadership", "documentation", "problem solving"}
KEYWORDS = (
    "Python",
    "SQL",
    "pandas",
    "Excel",
    "JavaScript",
    "TypeScript",
    "C++",
    "C#",
    ".NET",
    "React",
    "Node.js",
    "Flask",
    "Django",
    "Git",
    "GitHub",
    "Docker",
    "Kubernetes",
    "CSS",
    "HTML",
    "pytest",
    "Java",
    "Power BI",
    "Tableau",
    "Figma",
    "PyTorch",
    "TensorFlow",
    "AWS",
    "Azure",
    "REST APIs",
    "Statistics",
    "Communication",
    "Teamwork",
    "Documentation",
    "Leadership",
)


class Analyzer(Protocol):
    def analyze(self, document: ParsedDocument, job_description: str = "") -> Review: ...


@dataclass(frozen=True)
class ReportRecord:
    report: Report
    mode: MODE
    warnings: tuple[str, ...]
    structure_notes: tuple[str, ...]


def _mentions(text: str, term: str) -> bool:
    return bool(re.search(rf"(?<![\w+#]){re.escape(term.casefold())}(?![\w+#])", text.casefold()))


def _skill_groups(explicit: list[str]) -> SkillGroups:
    groups = SkillGroups(technical=[], tools=[], soft=[])
    for value in list(
        dict.fromkeys(skill.strip() for skill in explicit if 0 < len(skill.strip()) <= 100)
    )[:30]:
        target = (
            groups.tools
            if value.casefold() in TOOLS
            else groups.soft
            if value.casefold() in SOFT
            else groups.technical
        )
        if not any(value.casefold() == existing.casefold() for existing in target):
            target.append(value)
    return groups


def _rule_suggestions(review: Review) -> list[Suggestion]:
    result = []
    profile = review.sections.profile
    for section, entries in (("experience", profile.experience), ("projects", profile.projects)):
        for entry in entries:
            for line in entry.bullets:
                if not (0 < len(line) <= 400):
                    continue
                redacted = redact_contacts(line)
                if redacted != line or "[" in line or "]" in line:
                    continue
                action = line.split()[0].casefold().strip(",;:") in ACTION
                measurable = bool(NUMBER.search(line))
                if action and measurable:
                    continue
                core = line[2:] if line.startswith("I ") else line
                tightened = core != line and core and core.split()[0].casefold() in ACTION
                if tightened:
                    core = core[0].upper() + core[1:]
                else:
                    core = line
                marker = "[add metric]" if not measurable else "" if tightened else "[add outcome]"
                result.append(
                    Suggestion(
                        priority="high" if not (action or measurable) else "medium",
                        section=section,
                        original=line,
                        issue=(
                            "Lead with the action, then quantify the work if you can."
                            if tightened and not measurable
                            else "The line doesn't establish a concrete result."
                            if not measurable
                            else "The opening doesn't make your contribution clear."
                        ),
                        rewrite=f"{core.rstrip(' .')} {marker}".rstrip(),
                        placeholders=[marker] if marker else [],
                    )
                )
    return result[:8]


def assemble_report(
    document: ParsedDocument,
    job_description: str = "",
    *,
    analyzer: Analyzer | None = None,
    sample: bool = False,
) -> ReportRecord:
    review = (
        analyzer.analyze(document, job_description)
        if analyzer is not None and not sample
        else Review(detect_sections(document.text))
    )
    mode: MODE = (
        "sample"
        if sample
        else "rules"
        if analyzer is None
        else "partial"
        if review.warnings
        else "ai"
    )
    warnings = review.warnings.copy()
    if sample:
        warnings.insert(
            0, "SAMPLE data — synthetic resume and local analysis. No provider was called."
        )
    elif analyzer is None:
        warnings.append(
            "Rules-only analysis. No resume text or job description was sent to a provider."
        )
    if document.ocr_used:
        warnings.append(
            "Local OCR was used. Check extracted wording and scores against the original scan."
        )
    if document.skipped_scan_pages:
        pages = ", ".join(map(str, document.skipped_scan_pages))
        warnings.append(
            f"Scanned PDF pages not read: {pages}. Scores exclude their text. "
            "Enable local OCR or upload a searchable export if pages are still missing."
        )
    rules = score_rules(document, review.sections)
    overall, subscores = combine_scores(rules.subscores, review.judgments())
    skills = (
        SkillGroups(
            technical=review.skills.technical, tools=review.skills.tools, soft=review.skills.soft
        )
        if review.skills
        else _skill_groups(review.sections.profile.skills)
    )
    by_original: dict[str, Suggestion] = {}
    priority_order = {"high": 0, "medium": 1, "low": 2}
    for item in [
        *(review.experience.suggestions if review.experience else []),
        *_rule_suggestions(review),
    ]:
        by_original.setdefault(item.original.casefold(), item)
    suggestions = sorted(by_original.values(), key=lambda item: priority_order[item.priority])
    jd_match = None
    if job_description:
        terms = (
            review.jd_match.required_skills
            if review.jd_match
            else [term for term in KEYWORDS if _mentions(job_description, term)]
        )
        if not terms:
            warnings.append(
                "No supported job-description terms were found; keyword match is unavailable."
            )
        else:
            evidence = "\n".join(
                line
                for category, lines in review.sections.blocks.items()
                if category != "contact"
                for line in lines
            )
            # Fall back to the source when rules could not identify headings.
            evidence = evidence or document.text
            missing = [term for term in terms if not _mentions(evidence, term)]
            score = (200 * (len(terms) - len(missing)) + len(terms)) // (2 * len(terms))
            jd_match = JDMatch(score=score, missing_skills=missing)
    issues = list(dict.fromkeys([*rules.ats_issues, *(review.ats.issues if review.ats else [])]))
    notes = [note[:120] for note in review.structure.observations[:4]] if review.structure else []
    checks = rules.structure_checks
    notes.append(
        f"Contact: {checks['contact']}/10 · Headings: {checks['headings']}/10 · Date format: {checks['date_format']}/5."
    )
    notes.append(
        "DOCX pagination was not measured."
        if document.pages is None
        else f"PDF pages: {document.pages}. Length check: {checks['length']}/10."
    )
    report = Report(
        id=uuid4().hex,
        overall=overall,
        subscores=subscores,
        skills=skills,
        suggestions=suggestions[:8],
        ats_issues=issues,
        jd_match=jd_match,
        created_at=datetime.now(UTC),
    )
    return ReportRecord(report, mode, tuple(warnings), tuple(notes))


class ReportStore:
    """Capability ID storage; the next expiry timer also runs while the server is idle."""

    def __init__(self, ttl: int, limit: int) -> None:
        self.ttl = ttl
        self.limit = limit
        self._records: dict[str, tuple[float, ReportRecord]] = {}
        self._lock = Lock()
        self._timer: Timer | None = None

    def _purge(self) -> None:
        now = time.monotonic()
        for key in [key for key, (expiry, _) in self._records.items() if expiry <= now]:
            del self._records[key]

    def _schedule(self) -> None:
        if self._timer is None and self._records:
            expiry = min(expiry for expiry, _ in self._records.values())
            self._timer = Timer(max(0.01, expiry - time.monotonic()), self._expire)
            self._timer.daemon = True
            self._timer.start()

    def _expire(self) -> None:
        with self._lock:
            self._timer = None
            self._purge()
            self._schedule()

    def put(self, record: ReportRecord) -> None:
        with self._lock:
            self._purge()
            if len(self._records) >= self.limit:
                del self._records[next(iter(self._records))]
            self._records[record.report.id] = (time.monotonic() + self.ttl, record)
            self._schedule()

    def get(self, key: str) -> ReportRecord | None:
        with self._lock:
            self._purge()
            pair = self._records.get(key)
            return pair[1] if pair else None

    def delete(self, key: str) -> bool:
        with self._lock:
            self._purge()
            return self._records.pop(key, None) is not None


class RateLimit:
    def __init__(
        self, per_client: int, global_limit: int, clock: Callable[[], float] = time.monotonic
    ) -> None:
        self.per_client = per_client
        self.global_limit = global_limit
        self.clock = clock
        self.events: deque[tuple[float, str]] = deque()
        self.lock = Lock()

    def allow(self, client: str) -> bool:
        with self.lock:
            now = self.clock()
            while self.events and self.events[0][0] <= now - 60:
                self.events.popleft()
            if (
                len(self.events) >= self.global_limit
                or sum(ip == client for _, ip in self.events) >= self.per_client
            ):
                return False
            self.events.append((now, client))
            return True
