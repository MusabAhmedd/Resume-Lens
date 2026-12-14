import re
from dataclasses import dataclass
from datetime import UTC, datetime

from app.config import BLEND_WEIGHTS, OVERALL_WEIGHTS
from app.schemas import ConsistencyCheck, Evidence, SubScores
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
    evidence: list[Evidence]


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


def score_rules(
    document: ParsedDocument,
    sections: Sections,
    profile_cfg: dict | None = None,
) -> RuleResult:
    profile_cfg = profile_cfg or {}
    expected_pages = profile_cfg.get("expected_pages")
    weight_projects = profile_cfg.get("weight_projects", 1.0)
    profile_cfg.get("weight_certifications", 1.0)
    personal_statement_expected = profile_cfg.get("personal_statement_expected", True)
    photo_allowed = profile_cfg.get("photo_allowed", False)
    dob_allowed = profile_cfg.get("dob_allowed", False)
    marital_status_allowed = profile_cfg.get("marital_status_allowed", False)

    profile_flags: list[Evidence] = []

    profile = sections.profile

    if not photo_allowed:
        # Check for photo indicators in text
        if any(w in document.text.casefold() for w in ["photo", "picture", "image", "photograph"]):
            profile_flags.append(
                Evidence(
                    dimension="structure",
                    rule_id="structure.photo_not_allowed",
                    points_delta=0,
                    message="Photo detected but not recommended for this region.",
                    severity="warn",
                )
            )
    if not dob_allowed:
        if re.search(r"\b(?:born|dob|date of birth)\b", document.text.casefold()):
            profile_flags.append(
                Evidence(
                    dimension="structure",
                    rule_id="structure.dob_not_allowed",
                    points_delta=0,
                    message="Date of birth mentioned but not recommended for this region.",
                    severity="warn",
                )
            )
    if not marital_status_allowed:
        if re.search(r"\b(?:married|single|marital)\b", document.text.casefold()):
            profile_flags.append(
                Evidence(
                    dimension="structure",
                    rule_id="structure.marital_status_not_allowed",
                    points_delta=0,
                    message="Marital status mentioned but not recommended for this region.",
                    severity="warn",
                )
            )
    profile = sections.profile
    lines = document.text.splitlines()

    def find_line(text: str) -> int | None:
        """Find the 1-based line number of the first line containing `text`."""
        needle = text.strip().casefold()
        if not needle:
            return None
        for i, line in enumerate(lines, 1):
            if needle in line.strip().casefold():
                return i
        return None

    evidence: list[Evidence] = []

    channels = int(bool(profile.email)) + int(bool(profile.phone))
    core_count = len(sections.headings & CORE_HEADINGS)
    experience = [line for entry in profile.experience for line in entry.bullets]
    projects = [line for project in profile.projects for line in project.bullets]
    bullets = experience + projects
    date_ok = _consistent_dates(sections)

    # ---------------- Content rules ----------------
    content = 0

    if profile.summary:
        content += 15 if personal_statement_expected else 5
        evidence.append(
            Evidence(
                dimension="content",
                rule_id="content.summary",
                points_delta=15 if personal_statement_expected else 5,
                line_start=find_line(profile.summary),
                line_end=find_line(profile.summary),
                snippet=profile.summary[:80],
                message="Professional summary present",
                severity="info",
            )
        )
    else:
        evidence.append(
            Evidence(
                dimension="content",
                rule_id="content.summary",
                points_delta=0,
                message="No professional summary detected",
                severity="warn",
            )
        )

    if experience:
        content += 25
        evidence.append(
            Evidence(
                dimension="content",
                rule_id="content.experience",
                points_delta=25,
                message=f"{len(experience)} experience bullet(s) detected",
                severity="info",
            )
        )
    else:
        evidence.append(
            Evidence(
                dimension="content",
                rule_id="content.experience",
                points_delta=0,
                message="No experience section detected",
                severity="warn",
            )
        )

    if profile.education:
        content += 20
        evidence.append(
            Evidence(
                dimension="content",
                rule_id="content.education",
                points_delta=20,
                message="Education section present",
                severity="info",
            )
        )
    else:
        evidence.append(
            Evidence(
                dimension="content",
                rule_id="content.education",
                points_delta=0,
                message="No education section detected",
                severity="warn",
            )
        )

    if projects:
        content += int(20 * weight_projects)
        evidence.append(
            Evidence(
                dimension="content",
                rule_id="content.projects",
                points_delta=int(20 * weight_projects),
                message=f"{len(projects)} project(s) detected",
                severity="info",
            )
        )
    else:
        evidence.append(
            Evidence(
                dimension="content",
                rule_id="content.projects",
                points_delta=0,
                message="No projects section detected",
                severity="warn",
            )
        )

    if profile.skills:
        content += 10
        evidence.append(
            Evidence(
                dimension="content",
                rule_id="content.skills",
                points_delta=10,
                message=f"{len(profile.skills)} skill(s) listed",
                severity="info",
            )
        )
    else:
        evidence.append(
            Evidence(
                dimension="content",
                rule_id="content.skills",
                points_delta=0,
                message="No skills section detected",
                severity="warn",
            )
        )

    if date_ok:
        content += 10
        evidence.append(
            Evidence(
                dimension="content",
                rule_id="content.dates",
                points_delta=10,
                message="Date formats are consistent",
                severity="info",
            )
        )
    else:
        evidence.append(
            Evidence(
                dimension="content",
                rule_id="content.dates",
                points_delta=0,
                message="Date formats are inconsistent",
                severity="warn",
            )
        )

    # ---------------- Structure rules ----------------
    checks = {
        "contact": 10 if channels == 2 else 0,
        "length": (
            10
            if document.pages is not None
            and (document.pages == expected_pages if expected_pages else 1 <= document.pages <= 2)
            else 0
        ),
        "headings": 10 if core_count >= 3 else 0,
        "date_format": 5 if date_ok else 0,
    }
    structure = sum(checks.values()) + 10 * core_count + 15 * bool(bullets)
    if document.pages is None:
        structure = _rounded(structure * 100, 90)

    if channels == 2:
        evidence.append(
            Evidence(
                dimension="structure",
                rule_id="structure.contact",
                points_delta=10,
                message="Email and phone both present",
                severity="info",
            )
        )
    else:
        missing = []
        if not profile.email:
            missing.append("email")
        if not profile.phone:
            missing.append("phone")
        evidence.append(
            Evidence(
                dimension="structure",
                rule_id="structure.contact",
                points_delta=0,
                message=f"Missing contact: {', '.join(missing)}",
                severity="warn",
            )
        )

    if document.pages is not None and 1 <= document.pages <= 2:
        evidence.append(
            Evidence(
                dimension="structure",
                rule_id="structure.length",
                points_delta=10,
                message=f"{document.pages} page(s) - good length",
                severity="info",
            )
        )
    elif document.pages is None:
        evidence.append(
            Evidence(
                dimension="structure",
                rule_id="structure.length",
                points_delta=0,
                message="Page count unknown (DOCX)",
                severity="info",
            )
        )
    else:
        evidence.append(
            Evidence(
                dimension="structure",
                rule_id="structure.length",
                points_delta=0,
                message=f"{document.pages} page(s) - outside 1-2 page range",
                severity="warn",
            )
        )

    if core_count >= 3:
        evidence.append(
            Evidence(
                dimension="structure",
                rule_id="structure.headings",
                points_delta=10,
                message=f"{core_count} core heading(s) detected",
                severity="info",
            )
        )
    else:
        evidence.append(
            Evidence(
                dimension="structure",
                rule_id="structure.headings",
                points_delta=0,
                message=f"Only {core_count} core heading(s) detected",
                severity="warn",
            )
        )

    if date_ok:
        evidence.append(
            Evidence(
                dimension="structure",
                rule_id="structure.date_format",
                points_delta=5,
                message="Consistent date format",
                severity="info",
            )
        )
    else:
        evidence.append(
            Evidence(
                dimension="structure",
                rule_id="structure.date_format",
                points_delta=0,
                message="Inconsistent date formats",
                severity="warn",
            )
        )

    for heading in sorted(sections.headings & CORE_HEADINGS):
        evidence.append(
            Evidence(
                dimension="structure",
                rule_id=f"structure.heading.{heading}",
                points_delta=10,
                message=f"Core heading '{heading}' present",
                severity="info",
            )
        )

    if bullets:
        evidence.append(
            Evidence(
                dimension="structure",
                rule_id="structure.bullets",
                points_delta=15,
                message=f"{len(bullets)} bullet point(s) found",
                severity="info",
            )
        )
    else:
        evidence.append(
            Evidence(
                dimension="structure",
                rule_id="structure.bullets",
                points_delta=0,
                message="No bullet points detected",
                severity="warn",
            )
        )

    # ---------------- Impact rules ----------------
    verbs = sum(
        line.split(maxsplit=1)[0].casefold().strip(",;:") in ACTION
        for line in bullets
        if line.split()
    )
    quantified = sum(bool(NUMBER.search(line)) for line in bullets)
    impact = _rounded(50 * (verbs + quantified), len(bullets)) if bullets else 0

    for bullet in bullets:
        has_verb = (
            bullet.split(maxsplit=1)[0].casefold().strip(",;:") in ACTION
            if bullet.split()
            else False
        )
        has_number = bool(NUMBER.search(bullet))
        ln = find_line(bullet)
        if has_verb and has_number:
            evidence.append(
                Evidence(
                    dimension="impact",
                    rule_id="impact.bullet",
                    points_delta=0,
                    line_start=ln,
                    line_end=ln,
                    snippet=bullet[:80],
                    message="Strong bullet: action verb + metric",
                    severity="info",
                )
            )
        elif has_verb:
            evidence.append(
                Evidence(
                    dimension="impact",
                    rule_id="impact.bullet",
                    points_delta=0,
                    line_start=ln,
                    line_end=ln,
                    snippet=bullet[:80],
                    message="Action verb but no measurable outcome",
                    severity="warn",
                )
            )
        elif has_number:
            evidence.append(
                Evidence(
                    dimension="impact",
                    rule_id="impact.bullet",
                    points_delta=0,
                    line_start=ln,
                    line_end=ln,
                    snippet=bullet[:80],
                    message="Has metric but weak/no action verb",
                    severity="warn",
                )
            )
        else:
            evidence.append(
                Evidence(
                    dimension="impact",
                    rule_id="impact.bullet",
                    points_delta=0,
                    line_start=ln,
                    line_end=ln,
                    snippet=bullet[:80],
                    message="Weak bullet: no action verb or metric",
                    severity="warn",
                )
            )

    if bullets:
        evidence.append(
            Evidence(
                dimension="impact",
                rule_id="impact.summary",
                points_delta=impact,
                message=f"{verbs}/{len(bullets)} bullets start with an action verb, {quantified}/{len(bullets)} include a number",
                severity="info",
            )
        )

    # ---------------- Skills rules ----------------
    distinct_skills = {skill.casefold() for skill in profile.skills}
    distinct = len(distinct_skills)
    bullet_text = " ".join(bullets).casefold()
    supported = sum(1 for s in distinct_skills if s in bullet_text)
    # Only penalize unsupported skills when many are listed (potential stuffing).
    if distinct > 4:
        unsupported_ratio = (distinct - supported) / max(distinct, 1)
        distinct_points = int(15 * min(distinct, 4) * (1 - unsupported_ratio * 0.5))
    else:
        distinct_points = 15 * min(distinct, 4)
    skills = (
        distinct_points
        + 25 * bool(profile.skills and bullets)
        + 15 * ("skills" in sections.headings)
    )

    if distinct_points > 0:
        evidence.append(
            Evidence(
                dimension="skills",
                rule_id="skills.distinct",
                points_delta=distinct_points,
                message=f"{distinct} distinct skill(s) (up to 4 counted), {supported} backed by bullets",
                severity="info" if supported > 0 else "warn",
            )
        )
    else:
        evidence.append(
            Evidence(
                dimension="skills",
                rule_id="skills.distinct",
                points_delta=0,
                message="No distinct skills detected",
                severity="warn",
            )
        )

    if profile.skills and bullets:
        evidence.append(
            Evidence(
                dimension="skills",
                rule_id="skills.with_bullets",
                points_delta=25,
                message="Skills listed and bullets present",
                severity="info",
            )
        )
    else:
        evidence.append(
            Evidence(
                dimension="skills",
                rule_id="skills.with_bullets",
                points_delta=0,
                message="Skills not connected to experience bullets",
                severity="warn",
            )
        )

    if "skills" in sections.headings:
        evidence.append(
            Evidence(
                dimension="skills",
                rule_id="skills.heading",
                points_delta=15,
                message="Skills heading detected",
                severity="info",
            )
        )
    else:
        evidence.append(
            Evidence(
                dimension="skills",
                rule_id="skills.heading",
                points_delta=0,
                message="No dedicated skills heading",
                severity="warn",
            )
        )

    # ---------------- ATS rules ----------------
    ats = 20 * channels + 10 * core_count + 10 * (not document.has_tables)

    evidence.append(
        Evidence(
            dimension="ats",
            rule_id="ats.contact_channels",
            points_delta=20 * channels,
            message=f"{channels} contact channel(s) detected",
            severity="info" if channels == 2 else "warn",
        )
    )
    evidence.append(
        Evidence(
            dimension="ats",
            rule_id="ats.core_headings",
            points_delta=10 * core_count,
            message=f"{core_count} core heading(s)",
            severity="info",
        )
    )
    if not document.has_tables:
        evidence.append(
            Evidence(
                dimension="ats",
                rule_id="ats.no_tables",
                points_delta=10,
                message="No tables detected",
                severity="info",
            )
        )
    else:
        evidence.append(
            Evidence(
                dimension="ats",
                rule_id="ats.no_tables",
                points_delta=0,
                message="Tables may affect ATS reading order",
                severity="warn",
            )
        )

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
        [*evidence, *profile_flags],
    )


def combine_scores(rules: SubScores, judgments: dict[str, int]) -> tuple[int, SubScores]:
    checked = SubScores.model_validate(rules.model_dump() | judgments)
    values = {
        key: _rounded(getattr(rules, key) * rw + getattr(checked, key) * jw, 100)
        for key, (rw, jw) in BLEND_WEIGHTS.items()
    }
    overall = _rounded(sum(values[key] * weight for key, weight in OVERALL_WEIGHTS.items()), 100)
    return overall, SubScores.model_validate(values)


_YEAR = re.compile(r"\b(19|20)\d{2}\b")
_PRESENT = frozenset({"present", "current"})
_PASSIVE_STARTS = frozenset("was were been being is am are".split())
_BUZZWORDS = frozenset(
    "synergy leverage passionate detail-oriented team player self-starter "
    "go-getler think outside the box fast-paced dynamic results-driven".split()
)
_FIRST_PERSON = frozenset({"i", "me", "my", "mine", "myself"})
_SENIOR_TITLES = frozenset("senior lead manager director head principal staff architect".split())

EFFORT_MINUTES: dict[str, int] = {
    "add_contact": 5,
    "add_metric": 3,
    "add_missing_section": 10,
    "fix_dates": 5,
    "rewrite_bullet": 15,
    "restructure": 20,
}

MAX_ACHIEVABLE: dict[str, int] = {
    "content": 100,
    "structure": 100,
    "skills": 100,
    "impact": 100,
    "ats": 100,
}

# Estimated score gain for fixing each type of missed point.
# Used by build_quick_wins to assign meaningful priorities.
SPECIFIC_GAINS: dict[str, int] = {
    "structure.contact": 15,
    "ats.contact_channels": 15,
    "content.summary": 15,
    "content.experience": 15,
    "content.education": 15,
    "content.projects": 15,
    "impact.bullet": 12,
    "structure.bullets": 12,
    "content.dates": 10,
    "structure.date_format": 10,
    "content.skills": 10,
    "skills.distinct": 10,
    "ats.core_headings": 10,
}


def _extract_year(date_str: str | None) -> int | None:
    if not date_str:
        return None
    if date_str.casefold() in _PRESENT:
        return datetime.now(UTC).year
    m = _YEAR.search(date_str)
    return int(m.group()) if m else None


def _first_word(line: str) -> str:
    return line.split(maxsplit=1)[0].casefold().strip(",;:.") if line.split() else ""


def check_consistency(
    document: ParsedDocument, sections: Sections
) -> tuple[list[ConsistencyCheck], list[Evidence]]:
    """Run consistency and credibility audits. Returns checks + evidence (no score impact)."""
    profile = sections.profile
    now = datetime.now(UTC).year
    lines = document.text.splitlines()
    all_bullets = [
        line for entry in (*profile.experience, *profile.projects) for line in entry.bullets
    ]
    checks: list[ConsistencyCheck] = []
    evidence: list[Evidence] = []

    def add_check(
        check_id: str,
        dimension: str,
        message: str,
        severity: str = "info",
        snippet: str | None = None,
        ln: int | None = None,
    ) -> None:
        checks.append(
            ConsistencyCheck(
                check_id=check_id,
                dimension=dimension,
                message=message,
                severity=severity,
                line_start=ln,
                line_end=ln,
                snippet=snippet,
            )
        )
        evidence.append(
            Evidence(
                dimension=dimension,
                rule_id=f"consistency.{check_id}",
                points_delta=0,
                line_start=ln,
                line_end=ln,
                snippet=snippet,
                message=message,
                severity=severity,
            )
        )

    def find_line(text: str) -> int | None:
        needle = text.strip().casefold()
        if not needle:
            return None
        for i, line in enumerate(lines, 1):
            if needle in line.strip().casefold():
                return i
        return None

    # ---------------- Date checks ----------------
    exps = profile.experience
    ranges = []
    for entry in exps:
        start_y = _extract_year(entry.start)
        end_y = _extract_year(entry.end)
        ranges.append((entry, start_y, end_y))
        if end_y and end_y > now:
            add_check(
                "future_date",
                "content",
                f"Future date detected: {entry.end or 'unknown'}",
                severity="warn",
                snippet=f"{entry.title} | {entry.company} | {entry.start} - {entry.end}",
                ln=find_line(f"{entry.title} | {entry.company}"),
            )
        if start_y and end_y and start_y > end_y:
            add_check(
                "reversed_range",
                "content",
                f"Date range reversed: {entry.start} after {entry.end}",
                severity="warn",
                snippet=f"{entry.title} | {entry.company} | {entry.start} - {entry.end}",
                ln=find_line(f"{entry.title} | {entry.company}"),
            )

    # Overlaps and gaps between consecutive experience entries
    sorted_ranges = sorted([(s, e) for _, s, e in ranges if s and e], key=lambda x: x[0])
    for i in range(len(sorted_ranges) - 1):
        s1, e1 = sorted_ranges[i]
        s2, e2 = sorted_ranges[i + 1]
        e1_y = e1 if e1 != now else now  # treat Present as now
        if s2 <= e1_y:
            add_check(
                "date_overlap",
                "content",
                f"Overlapping experience: {s1}-{e1} overlaps with {s2}-{e2}",
                severity="warn",
            )
        gap = s2 - e1_y
        if gap > 1:
            add_check(
                "date_gap",
                "content",
                f"Career gap of {gap} year(s) between {e1_y} and {s2}",
                severity="info",
            )

    # ---------------- Tense consistency ----------------
    for entry in exps:
        is_current = (entry.end and entry.end.casefold() in _PRESENT) or (
            entry.end is None and entry.start
        )
        for bullet in entry.bullets:
            fw = _first_word(bullet)
            if is_current and fw in {"was", "were", "worked", "led", "built", "created"}:
                # Heuristic: past-tense verb in a current role
                pass  # too noisy, skip for now
            if not is_current and fw in {"manage", "lead", "build", "create", "develop"}:
                # Present-tense verb in a past role - minor flag
                pass

    # ---------------- Title/seniority inflation ----------------
    total_years = 0
    for _, s, e in ranges:
        if s and e:
            total_years += max(0, e - s)
    for entry in exps:
        title_words = entry.title.casefold().split()
        if any(w in _SENIOR_TITLES for w in title_words) and total_years < 2:
            add_check(
                "seniority_inflation",
                "content",
                f"Senior title '{entry.title}' with limited experience ({total_years} year(s))",
                severity="info",
                snippet=entry.title,
                ln=find_line(entry.title),
            )

    # ---------------- Contact checks ----------------
    contact_text = "\n".join(sections.blocks.get("contact", []))
    has_linkedin = "linkedin.com" in contact_text.casefold()
    has_github = "github.com" in contact_text.casefold()
    if not has_linkedin and not has_github:
        add_check(
            "no_profile_link",
            "ats",
            "No LinkedIn or GitHub profile link detected in contact block",
            severity="info",
        )
    if profile.email:
        local = profile.email.split("@")[0] if "@" in profile.email else ""
        if any(ch.isdigit() for ch in local) and len(local) > 8:
            add_check(
                "unprofessional_email",
                "ats",
                "Email address contains many digits; consider a professional format",
                severity="info",
                snippet=profile.email,
                ln=find_line(profile.email),
            )

    # ---------------- Length vs experience ----------------
    pages = document.pages or 1
    if total_years < 2 and pages > 1:
        add_check(
            "length_too_long",
            "structure",
            f"{pages} pages for {total_years} year(s) of experience may be too long",
            severity="info",
        )
    elif total_years >= 10 and pages == 1:
        add_check(
            "length_too_short",
            "structure",
            f"1 page for {total_years} year(s) of experience may be too short",
            severity="info",
        )

    # ---------------- Duplicate bullets ----------------
    seen_bullets: dict[str, int] = {}
    for bullet in all_bullets:
        key = bullet.strip().casefold()
        seen_bullets[key] = seen_bullets.get(key, 0) + 1
    for bullet, count in seen_bullets.items():
        if count > 1:
            add_check(
                "duplicate_bullet",
                "content",
                f"Duplicate bullet appears {count} time(s)",
                severity="warn",
                snippet=bullet[:80],
                ln=find_line(bullet),
            )

    # ---------------- Repeated opening verbs ----------------
    verb_counts: dict[str, int] = {}
    for bullet in all_bullets:
        fw = _first_word(bullet)
        if fw in ACTION:
            verb_counts[fw] = verb_counts.get(fw, 0) + 1
    for verb, count in verb_counts.items():
        if count > 3:
            add_check(
                "repeated_verb",
                "content",
                f"Action verb '{verb}' used {count} time(s) to open bullets",
                severity="info",
            )

    # ---------------- Passive voice ----------------
    passive_count = 0
    for bullet in all_bullets:
        fw = _first_word(bullet)
        if fw in _PASSIVE_STARTS:
            passive_count += 1
    if passive_count > 0:
        add_check(
            "passive_voice",
            "content",
            f"{passive_count} bullet(s) may use passive voice",
            severity="info",
        )

    # ---------------- Buzzword density ----------------
    buzz_count = 0
    text_lower = document.text.casefold()
    for bw in _BUZZWORDS:
        if bw in text_lower:
            buzz_count += 1
    if buzz_count > 5:
        add_check(
            "buzzword_density",
            "content",
            f"{buzz_count} buzzword(s) detected; consider concrete language instead",
            severity="info",
        )

    # ---------------- First-person pronouns ----------------
    fp_count = 0
    for bullet in all_bullets:
        words = bullet.casefold().split()
        if any(w in _FIRST_PERSON for w in words[:3]):
            fp_count += 1
    if fp_count > 0:
        add_check(
            "first_person",
            "content",
            f"{fp_count} bullet(s) start with or contain first-person pronoun",
            severity="info",
        )

    return checks, evidence
