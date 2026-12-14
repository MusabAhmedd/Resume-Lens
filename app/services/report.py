import json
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

from app.schemas import (
    ATSProfileSchema,
    ATSSimulationResult,
    ConsistencyCheck,
    Evidence,
    FixSuggestion,
    InterviewQuestion,
    JDMatch,
    JDResult,
    Report,
    SkillGroups,
    SkillProof,
    SkimItem,
    SkimResult,
    SubScores,
    Suggestion,
)
from app.services.chains import Review, redact_contacts
from app.services.parser import ParsedDocument
from app.services.rubric import (
    ACTION,
    EFFORT_MINUTES,
    MAX_ACHIEVABLE,
    NUMBER,
    SPECIFIC_GAINS,
    _consistent_dates,
    check_consistency,
    combine_scores,
    score_rules,
)
from app.services.sections import Sections, detect_sections

SAMPLES = Path(__file__).resolve().parents[2] / "data" / "sample"
MODE = Literal["sample", "rules", "ai", "partial"]
TOOLS = {"git", "docker", "excel", "pytest", "pandas", "power bi", "tableau", "figma", "github"}
SOFT = {"communication", "teamwork", "leadership", "documentation", "problem solving"}
VAGUE_STARTS = frozenset(
    "helped assisted worked on responsible for involved in participated contributed to".split()
)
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

SKILL_ALIASES = {
    "ml": "Machine Learning",
    "ai": "Artificial Intelligence",
    "dl": "Deep Learning",
    "nlp": "Natural Language Processing",
    "cv": "Computer Vision",
    "llm": "Large Language Models",
    "genai": "Generative AI",
    "tf": "TensorFlow",
    "pt": "PyTorch",
    "js": "JavaScript",
    "ts": "TypeScript",
    "cpp": "C++",
    "c#": "C#",
    "dotnet": ".NET",
    "reactjs": "React",
    "react.js": "React",
    "nodejs": "Node.js",
    "node.js": "Node.js",
    "expressjs": "Express.js",
    "express.js": "Express.js",
    "mongodb": "MongoDB",
    "mysql": "MySQL",
    "postgresql": "PostgreSQL",
    "psql": "PostgreSQL",
    "redis": "Redis",
    "docker": "Docker",
    "k8s": "Kubernetes",
    "kubernetes": "Kubernetes",
    "aws": "AWS",
    "azure": "Azure",
    "gcp": "Google Cloud Platform",
    "git": "Git",
    "github": "GitHub",
    "gitlab": "GitLab",
    "ci/cd": "CI/CD",
    "rest": "REST APIs",
    "restful": "REST APIs",
    "graphql": "GraphQL",
    "fastapi": "FastAPI",
    "streamlit": "Streamlit",
    "plotly": "Plotly",
    "scikit-learn": "scikit-learn",
    "sklearn": "scikit-learn",
    "huggingface": "HuggingFace",
    "hugging face": "HuggingFace",
    "langchain": "LangChain",
    "faiss": "FAISS",
    "groq": "Groq",
    "YOLOv8": "YOLOv8",
    "yolov8": "YOLOv8",
    "bilstm": "BiLSTM",
    "bi-lstm": "BiLSTM",
    "cnn": "CNN",
    "rnn": "RNN",
    "lstm": "LSTM",
    "transformer": "Transformer",
    "transformers": "Transformer",
    "attention": "Attention Mechanisms",
    "prompt engineering": "Prompt Engineering",
    "prompt design": "Prompt Engineering",
    "agile": "Agile",
    "scrum": "Scrum",
    "kanban": "Kanban",
    "arduino": "Arduino",
    "raspberry pi": "Raspberry Pi",
    "ble": "Bluetooth Low Energy",
    "gatt": "GATT",
    "i2c": "I2C",
    "ic7447": "IC7447",
    "model evaluation": "Model Evaluation",
    "attention visualization": "Attention Visualization",
    "retrieval pipelines": "Retrieval Pipelines",
    "real-time inference": "Real-time Inference",
    "agile methodologies": "Agile",
    "ble gatt": "BLE GATT",
    "transformer architectures": "Transformer",
}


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
    seen: set[str] = set()
    for raw in explicit:
        value = raw.strip()
        if not (0 < len(value) <= 100):
            continue
        # Split compound skills on '/' so each part is categorized independently.
        # Keep the original display name for output, use canonical key for dedup.
        keys = _canonicalize_skill(value)
        if not keys:
            continue
        # Use the first canonical key as the dedup key, but display the original value.
        if keys[0] in seen:
            continue
        seen.add(keys[0])
        target = (
            groups.tools
            if keys[0] in TOOLS
            else groups.soft
            if keys[0] in SOFT
            else groups.technical
        )
        if not any(existing.lower() == value.lower() for existing in target):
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

                # Build a context-aware placeholder based on the bullet content
                # and section. Generic placeholders like "[X users]" don't fit
                # sales or project-management lines.
                lower = line.casefold()
                is_project = section == "projects"
                is_sales_or_pm = any(
                    w in lower
                    for w in ("sales", "client", "project", "client website", "requirement")
                )
                is_hackathon = any(w in lower for w in ("hackathon", "prototype", "peer team"))
                has_people_words = any(w in lower for w in ("user", "customer", "client", "people"))
                has_time_words = any(
                    w in lower for w in ("time", "hour", "day", "week", "month", "year")
                )
                has_money_words = any(
                    w in lower for w in ("money", "revenue", "cost", "budget", "dollar", "$")
                )
                has_percent_words = any(
                    w in lower
                    for w in ("percent", "%", "growth", "increase", "decrease", "improve")
                )

                if is_project and has_people_words:
                    metric_placeholder = "[X users]"
                elif is_project and has_time_words:
                    metric_placeholder = "[X time saved]"
                elif is_project and has_money_words:
                    metric_placeholder = "[X amount]"
                elif is_project:
                    metric_placeholder = "[X features built]"
                elif is_sales_or_pm:
                    metric_placeholder = "[N client websites]"
                elif is_hackathon:
                    metric_placeholder = "[features built]"
                elif has_people_words:
                    metric_placeholder = "[X users]"
                elif has_time_words:
                    metric_placeholder = "[X time saved]"
                elif has_money_words:
                    metric_placeholder = "[X amount]"
                elif has_percent_words:
                    metric_placeholder = "[X%]"
                else:
                    metric_placeholder = "[metric]"

                if not measurable and not action:
                    rewrite = f"{core.rstrip(' .')} {metric_placeholder}. [add outcome]"
                    placeholders = [metric_placeholder, "[add outcome]"]
                    issue = "No action verb or measurable outcome. Start with a strong verb and add a metric."
                    priority = "high"
                elif not measurable:
                    rewrite = f"{core.rstrip(' .')} {metric_placeholder}"
                    placeholders = [metric_placeholder]
                    issue = "Action verb present but no measurable outcome. Add a specific number or percentage."
                    priority = "medium"
                else:
                    rewrite = f"{core.rstrip(' .')} [add outcome]"
                    placeholders = ["[add outcome]"]
                    issue = "Measurable outcome present but weak action verb. Start with a stronger verb."
                    priority = "medium"

                result.append(
                    Suggestion(
                        priority=priority,
                        section=section,
                        original=line,
                        issue=issue,
                        rewrite=rewrite,
                        placeholders=placeholders,
                    )
                )

    # Contact information problems
    if not profile.email:
        result.append(
            Suggestion(
                priority="high",
                section="contact",
                original="",
                issue="No email address detected in the contact block.",
                rewrite="Add a professional email address at the top of your resume.",
                placeholders=[],
            )
        )
    if not profile.phone:
        result.append(
            Suggestion(
                priority="high",
                section="contact",
                original="",
                issue="No phone number detected in the contact block.",
                rewrite="Add a phone number so recruiters can reach you.",
                placeholders=[],
            )
        )

    # Missing core headings
    headings = review.sections.headings
    core_headings = {"summary", "experience", "education", "skills"}
    missing_headings = core_headings - headings
    for heading in sorted(missing_headings):
        result.append(
            Suggestion(
                priority="medium",
                section=heading,
                original="",
                issue=f"No '{heading}' section detected. Add one to help ATS parsers and recruiters.",
                rewrite=f"Add a '{heading.title()}' section with relevant content.",
                placeholders=[],
            )
        )

    # Date consistency
    if not _consistent_dates(review.sections):
        result.append(
            Suggestion(
                priority="medium",
                section="experience",
                original="",
                issue="Date formats are inconsistent across experience entries.",
                rewrite="Use one date format (e.g., 'Jan 2023 - Present') throughout all entries.",
                placeholders=[],
            )
        )

    # Weak/vague action verbs
    VAGUE_STARTS = frozenset(
        "helped assisted worked on responsible for involved in participated contributed to".split()
    )
    for section, entries in (("experience", profile.experience), ("projects", profile.projects)):
        for entry in entries:
            for line in entry.bullets:
                if not line or line.startswith(("- ", "• ")):
                    continue
                first_word = line.split()[0].casefold().strip(",;:") if line.split() else ""
                if first_word in VAGUE_STARTS:
                    result.append(
                        Suggestion(
                            priority="high",
                            section=section,
                            original=line,
                            issue=f"Starts with a weak phrase ('{first_word}') instead of a strong action verb.",
                            rewrite=f"Replace '{first_word}' with a strong action verb like Built, Created, or Led.",
                            placeholders=[],
                        )
                    )
                    break

    # Short bullets without context
    for section, entries in (("experience", profile.experience), ("projects", profile.projects)):
        for entry in entries:
            for line in entry.bullets:
                if len(line.split()) <= 6 and line.split()[0].casefold().strip(",;:") in ACTION:
                    result.append(
                        Suggestion(
                            priority="medium",
                            section=section,
                            original=line,
                            issue="Bullet is very short and lacks context or measurable impact.",
                            rewrite=f"{line} [add context] [add metric]",
                            placeholders=["[add context]", "[add metric]"],
                        )
                    )
                    break

    # Missing summary
    if not profile.summary:
        result.append(
            Suggestion(
                priority="low",
                section="summary",
                original="",
                issue="No professional summary detected. A summary helps frame your experience.",
                rewrite="Add a 2-3 sentence summary highlighting your key skills and experience.",
                placeholders=[],
            )
        )

    return result[:12]


def _canonicalize_skill(skill: str) -> list[str]:
    """Return canonical skill name(s), splitting compound skills on '/'.

    'JavaScript/TypeScript' -> ['javascript', 'typescript']
    'BLE/GATT' -> ['ble gatt']
    'bilstm' -> ['bilstm'] (alias maps to 'BiLSTM')
    """
    key = skill.strip().casefold()
    canon = SKILL_ALIASES.get(key, key)
    # Split compound skills on '/' so each part is matched independently.
    parts = [p.strip() for p in canon.split("/") if p.strip()]
    return [p.casefold() for p in parts]


def build_skill_audit(sections: Sections) -> list[SkillProof]:
    """Audit each skill for evidence in experience/projects bullets and label lines."""
    profile = sections.profile
    all_bullets = [
        line for entry in (*profile.experience, *profile.projects) for line in entry.bullets
    ]
    # Also include label lines (e.g., "Tech: ...") as evidence sources.
    all_evidence_lines = list(all_bullets)
    for entry in (*profile.experience, *profile.projects):
        all_evidence_lines.extend(entry.headers)
    bullet_text = " ".join(all_evidence_lines).casefold()

    # Canonicalize skills from the skills list
    seen: set[str] = set()
    canonical_skills: list[tuple[str, list[str]]] = []  # (display_name, canonical_keys)
    for skill in profile.skills:
        keys = _canonicalize_skill(skill)
        if not keys:
            continue
        # Use all canonical keys as dedup keys to prevent split parts
        # (e.g., "gatt" from "BLE/GATT") from being flagged as missing skills.
        # Also add the original skill key so alias words in bullets don't
        # get re-flagged as missing skills.
        if any(k in seen for k in keys):
            continue
        seen.update(keys)
        seen.add(skill.strip().casefold())
        canonical_skills.append((skill, keys))

    # Categorize
    proofs: list[SkillProof] = []
    for skill, keys in canonical_skills:
        # A skill is "mentioned" if ANY of its canonical keys appear in evidence.
        in_evidence = any(key in bullet_text for key in keys)
        # Check if any evidence line containing the skill also has a number
        proven = False
        evidence_line = None
        for line in all_evidence_lines:
            lcase = line.casefold()
            if any(key in lcase for key in keys):
                evidence_line = line
                if NUMBER.search(line):
                    proven = True
                    break
        if proven:
            status = "proven"
            suggestion = None
        elif in_evidence:
            status = "mentioned"
            suggestion = f"Add a metric or outcome to the evidence using '{skill}'"
        else:
            status = "unsupported"
            suggestion = f"Add a project or experience bullet showing how you used '{skill}', or remove it from the skills list."
        # Determine category
        category = "technical"
        if skill.casefold() in SOFT:
            category = "soft"
        elif skill.casefold() in TOOLS:
            category = "tools"
        proofs.append(
            SkillProof(
                skill=skill,
                category=category,
                status=status,
                evidence_line=evidence_line,
                suggestion=suggestion,
            )
        )

    # Detect skills used in bullets but missing from skills list
    BULLET_STOP = frozenset(
        "a an the and or but if then else for to of in on at by with from as into through during before after above below between under again further once here there when where why how all any both each few more most other some such no nor not only own same so than too very can will just should now into over think also back even well could because any these those our their me myself ourselves you your yours yourself yourselves he him his himself she her hers herself it itself they them their theirs themselves what which who whom this that these those accuracy across android app".split()
    )
    bullet_words = set()
    for bullet in all_bullets:
        # Split on whitespace AND "/" to catch compound skills like
        # "JavaScript/TypeScript" -> "javascript", "typescript".
        for word in re.split(r"[\s/]+", bullet.casefold()):
            word = word.strip('.,;:()[]"/')
            if len(word) < 3 or word in BULLET_STOP:
                continue
            # Skip words that start with digits (e.g., "109k+", "23-class", "83%")
            if word[0].isdigit():
                continue
            # Only treat a bullet word as a potential skill if it is a known
            # skill alias/abbreviation. Otherwise common English words like
            # "applying" or "architectures" would be flagged as missing skills.
            if word not in SKILL_ALIASES:
                continue
            # If the alias itself is already covered by a skill in the list,
            # don't re-flag it as missing.
            if word in seen:
                continue
            canon = _canonicalize_skill(word)
            for c in canon:
                if c not in seen:
                    bullet_words.add(c)
    missing_from_list = [s for s in sorted(bullet_words) if s not in seen]
    for skill in missing_from_list[:5]:
        proofs.append(
            SkillProof(
                skill=skill,
                category="technical",
                status="unsupported",
                evidence_line=None,
                suggestion=f"'{skill}' appears in your experience but is missing from the Skills list.",
            )
        )

    return proofs


def build_skim_summary(document: ParsedDocument, sections: Sections) -> SkimResult:
    """Simulate a 6-second recruiter skim. Heuristic only, not eye-tracking data."""
    profile = sections.profile
    lines = document.text.splitlines()
    total = len(lines)
    third = max(1, total // 3)
    top_third = lines[:third]
    top_text = " ".join(top_third).casefold()

    seen_first: list[SkimItem] = []
    missing_or_buried: list[str] = []
    score = 0

    # Name + title in top third
    if profile.name and any(profile.name.casefold() in line.casefold() for line in top_third):
        score += 25
        seen_first.append(
            SkimItem(
                what=f"Name: {profile.name}",
                where="top_third",
                confidence="high",
            )
        )
    else:
        missing_or_buried.append("Name not clearly visible in the top third of the page.")

    # Contact in top third
    if profile.email and any(profile.email in line for line in top_third):
        score += 15
        seen_first.append(
            SkimItem(
                what="Contact: email present",
                where="top_third",
                confidence="high",
            )
        )
    if profile.phone and any(profile.phone in line for line in top_third):
        score += 10
        seen_first.append(
            SkimItem(
                what="Contact: phone present",
                where="top_third",
                confidence="high",
            )
        )

    # Most recent role in top third
    if profile.experience:
        recent = profile.experience[0]
        role_text = f"{recent.title} {recent.company}".casefold()
        if any(role_text in line.casefold() for line in top_third):
            score += 20
            seen_first.append(
                SkimItem(
                    what=f"Recent role: {recent.title} at {recent.company}",
                    where="top_third",
                    confidence="high",
                )
            )
        else:
            missing_or_buried.append(
                f"Most recent role ({recent.title} at {recent.company}) is not in the top third."
            )

    # Education in top third
    if profile.education:
        edu = profile.education[0]
        edu_text = f"{edu.degree} {edu.institution}".casefold()
        if any(edu_text in line.casefold() for line in top_third):
            score += 15
            seen_first.append(
                SkimItem(
                    what=f"Education: {edu.degree} at {edu.institution}",
                    where="top_third",
                    confidence="medium",
                )
            )
        else:
            missing_or_buried.append("Education details are buried below the top third.")

    # Skills keywords in top third
    top_skills: list[str] = []
    if profile.skills:
        top_skills = [s for s in profile.skills[:5] if s.casefold() in top_text]
        if top_skills:
            score += 15
            seen_first.append(
                SkimItem(
                    what=f"Top skills: {', '.join(top_skills[:3])}",
                    where="top_third",
                    confidence="medium",
                )
            )
        else:
            missing_or_buried.append(
                "Key skills from the skills list are not visible in the top third."
            )

    # Strong metric in top third
    has_metric = any(NUMBER.search(line) for line in top_third)
    if has_metric:
        score += 15
        seen_first.append(
            SkimItem(
                what="Measurable metric visible early",
                where="top_third",
                confidence="medium",
            )
        )
    else:
        missing_or_buried.append("No measurable metric (number/percentage) in the top third.")

    # Cap score
    score = min(score, 100)

    summary_parts = []
    if profile.name:
        summary_parts.append(f"Recruiter likely sees: {profile.name}")
    if profile.experience:
        summary_parts.append(
            f"Recent role: {profile.experience[0].title} at {profile.experience[0].company}"
        )
    if top_skills:
        summary_parts.append(f"Top keyword: {top_skills[0]}")
    if has_metric:
        summary_parts.append("Strong metric in the top third")
    else:
        summary_parts.append("Consider moving a quantified achievement higher on the page")
    summary = ". ".join(summary_parts) + "."

    return SkimResult(
        score=score,
        seen_first=seen_first,
        missing_or_buried=missing_or_buried,
        summary=summary,
    )


def build_ats_simulation(document: ParsedDocument, sections: Sections) -> ATSSimulationResult:
    """Simulate how different ATS parsers would read the resume.

    Scores are computed from real findings, not fixed offsets:
    - Contact info completeness (email + phone)
    - Standard section headings
    - Simple formatting (no tables, single column)
    - Conventional date formats
    """
    profile = sections.profile
    headings = sections.headings
    text = document.text
    lines = text.splitlines()

    # Base score from real, provable factors
    contact_score = 0
    if profile.email:
        contact_score += 25
    if profile.phone:
        contact_score += 25

    heading_score = min(len(headings & {"summary", "experience", "education", "skills"}) * 10, 40)

    date_score = 0
    if _consistent_dates(sections):
        date_score = 10

    # Formatting score
    format_score = 10
    if document.has_tables:
        format_score = 0
    # Detect multi-column via indentation
    indents = set()
    for line in lines:
        if line.strip():
            indent = len(line) - len(line.lstrip())
            if indent > 0:
                indents.add(indent)
    if len(indents) > 2:
        format_score = 0

    base = min(contact_score + heading_score + date_score + format_score, 100)

    def make_profile(
        name: str,
        table_penalty: int,
        column_penalty: int,
        extra_failures: list[str],
    ) -> ATSProfileSchema:
        failures = list(extra_failures)
        score = base
        if document.has_tables:
            score -= table_penalty
            failures.append("Tables detected: ATS may misread cell order.")
        # Detect potential multi-column patterns (two or more distinct indentation levels)
        if len(indents) > 2:
            score -= column_penalty
            failures.append("Multiple indentation levels detected: possible multi-column layout.")
        if not profile.email and not profile.phone:
            failures.append("No contact info in plain-text block.")
        if len(headings) < 3:
            failures.append("Fewer than 3 conventional section headings detected.")
        preview = text[:200] + ("…" if len(text) > 200 else "")
        detected = sorted(headings)
        return ATSProfileSchema(
            profile=name,
            safety_score=max(0, min(100, score)),
            extracted_text_preview=preview,
            sections_detected=detected,
            parse_failures=failures,
        )

    profiles = [
        make_profile(
            "strict",
            table_penalty=35,
            column_penalty=35,
            extra_failures=[
                "Strict parser reads linearly only.",
                "Headers/footers may be dropped.",
            ],
        ),
        make_profile(
            "standard",
            table_penalty=20,
            column_penalty=20,
            extra_failures=[
                "Standard parser handles basic layout.",
                "Multi-column layouts may cause reading-order issues.",
            ],
        ),
        make_profile(
            "lenient",
            table_penalty=10,
            column_penalty=10,
            extra_failures=[
                "Lenient parser handles most layouts.",
                "Some creative formatting may not survive parsing.",
            ],
        ),
    ]

    return ATSSimulationResult(profiles=profiles)


def build_jd_results(
    document: ParsedDocument, sections: Sections, job_descriptions: list[dict]
) -> list[JDResult]:
    """Match resume against multiple job descriptions. Returns ranked results."""
    profile = sections.profile
    all_skills = [s.casefold() for s in profile.skills]
    bullet_text = " ".join(
        line for entry in (*profile.experience, *profile.projects) for line in entry.bullets
    ).casefold()
    results: list[JDResult] = []

    for jd in job_descriptions[:5]:
        jd_text = (jd.get("text") or "").casefold()
        if not jd_text:
            continue
        jd_title = jd.get("title")
        jd_company = jd.get("company")

        # Extract JD keywords (simple: words of 4+ chars that aren't stop words)
        stop = frozenset(
            "the and for with require required experience skills able able work work team team "
            "strong strong able able candidate candidate position position role role".split()
        )
        jd_words = [
            w.strip(".,;:()[]\"'") for w in jd_text.split() if len(w) >= 4 and w not in stop
        ]
        jd_keywords = list(dict.fromkeys(jd_words))[:30]

        matched: list[str] = []
        missing: list[str] = []
        match_type = "exact"
        for kw in jd_keywords:
            kw_cf = kw.casefold()
            # Check exact match in skills or bullets
            if kw_cf in all_skills or kw_cf in bullet_text:
                matched.append(kw)
            elif any(
                kw_cf in SKILL_ALIASES.get(s.casefold(), s.casefold()) for s in profile.skills
            ):
                matched.append(kw)
                match_type = "alias"
            else:
                missing.append(kw)

        total = len(jd_keywords)
        match_score = int((len(matched) / max(total, 1)) * 100) if total else 0

        # Stuffing detection
        stuffing = False
        stuffing_reason = None
        kw_counts: dict[str, int] = {}
        full_text = document.text.casefold()
        for kw in jd_keywords:
            kw_counts[kw] = full_text.count(kw.casefold())
        for kw, count in kw_counts.items():
            if count > 3:
                stuffing = True
                stuffing_reason = f"Keyword '{kw}' appears {count} times — possible stuffing."
                break
        # Check for skills-only keywords (in skills list but not in bullets)
        for kw in matched:
            if kw not in bullet_text and kw in all_skills:
                stuffing = True
                stuffing_reason = f"Keyword '{kw}' only in skills list, not backed by experience."
                break

        suggestions = []
        for m in missing[:5]:
            suggestions.append(f"Consider adding truthful experience with '{m}' if you have it.")

        results.append(
            JDResult(
                title=jd_title,
                company=jd_company,
                match_score=match_score,
                matched_skills=matched,
                missing_skills=missing,
                match_type=match_type,
                stuffing_detected=stuffing,
                stuffing_reason=stuffing_reason,
                suggestions=suggestions,
            )
        )

    # Rank by match score desc
    results.sort(key=lambda r: r.match_score, reverse=True)
    return results


EFFORT_BY_RULE: dict[str, str] = {
    "content.summary": "add_missing_section",
    "content.experience": "add_missing_section",
    "content.education": "add_missing_section",
    "content.projects": "add_missing_section",
    "content.skills": "add_missing_section",
    "content.dates": "fix_dates",
    "structure.contact": "add_contact",
    "structure.length": "restructure",
    "structure.headings": "add_missing_section",
    "structure.date_format": "fix_dates",
    "structure.bullets": "rewrite_bullet",
    "impact.bullet": "add_metric",
    "impact.summary": "add_metric",
    "skills.distinct": "add_missing_section",
    "skills.with_bullets": "rewrite_bullet",
    "skills.heading": "add_missing_section",
    "ats.contact_channels": "add_contact",
    "ats.core_headings": "add_missing_section",
    "ats.no_tables": "restructure",
    "consistency.future_date": "fix_dates",
    "consistency.reversed_range": "fix_dates",
    "consistency.date_overlap": "fix_dates",
    "consistency.date_gap": "fix_dates",
    "consistency.seniority_inflation": "restructure",
    "consistency.no_profile_link": "add_contact",
    "consistency.unprofessional_email": "add_contact",
    "consistency.length_too_long": "restructure",
    "consistency.length_too_short": "restructure",
    "consistency.duplicate_bullet": "rewrite_bullet",
    "consistency.repeated_verb": "rewrite_bullet",
    "consistency.passive_voice": "rewrite_bullet",
    "consistency.buzzword_density": "rewrite_bullet",
    "consistency.first_person": "rewrite_bullet",
}


def build_interview_questions(
    sections: Sections,
    skill_audit: list[SkillProof],
    consistency_checks: list[ConsistencyCheck],
) -> list[InterviewQuestion]:
    """Generate interview questions from resume evidence. Each cites the triggering line."""
    profile = sections.profile
    questions: list[InterviewQuestion] = []

    # Project deep-dives
    for project in profile.projects:
        if project.bullets:
            questions.append(
                InterviewQuestion(
                    category="project",
                    question=f"Tell me about your project '{project.name}'. What was your role and what did you build?",
                    hint="Focus on your specific contribution, the technologies used, and the outcome.",
                    trigger_line=project.name,
                )
            )

    # Skill verification (from skill audit)
    for proof in skill_audit:
        if proof.status in ("mentioned", "unsupported"):
            questions.append(
                InterviewQuestion(
                    category="skill",
                    question=f"How have you used {proof.skill} in practice?",
                    hint="Describe a specific situation where you applied this skill and the result.",
                    trigger_line=proof.evidence_line,
                )
            )

    # Metric defence (from bullets with numbers)
    NUMBER_RE = re.compile(r"(?<!\w)\d+(?:[.,]\d+)?")
    for entry in (*profile.experience, *profile.projects):
        for bullet in entry.bullets:
            if NUMBER_RE.search(bullet):
                questions.append(
                    InterviewQuestion(
                        category="metric",
                        question=f"How did you measure the results in: '{bullet[:60]}...'?",
                        hint="Be specific about the metric, how you measured it, and the timeframe.",
                        trigger_line=bullet,
                    )
                )
                break  # One metric question per entry to avoid too many

    # Gaps/transitions (from consistency checks)
    for check in consistency_checks:
        if check.check_id in ("date_gap", "date_overlap"):
            questions.append(
                InterviewQuestion(
                    category="gap",
                    question=f"Can you explain {check.message.lower()}?",
                    hint="Be honest and concise. Focus on what you did during the period.",
                    trigger_line=check.snippet,
                )
            )

    # Technical questions (role-specific)
    if profile.experience:
        recent = profile.experience[0]
        if recent.title:
            questions.append(
                InterviewQuestion(
                    category="technical",
                    question=f"What are the key technical challenges in a {recent.title} role, and how have you handled them?",
                    hint="Draw from your experience and be specific about tools and approaches.",
                    trigger_line=f"{recent.title} at {recent.company}",
                )
            )

    # Cap at 10 questions
    return questions[:10]


def build_quick_wins(
    evidence: list[Evidence], subscores: SubScores
) -> tuple[list[FixSuggestion], int]:
    """Build prioritized fix suggestions from evidence. Returns (suggestions, max_projected_gain)."""
    wins: list[FixSuggestion] = []
    dimension_cap = {k: MAX_ACHIEVABLE[k] - getattr(subscores, k) for k in MAX_ACHIEVABLE}
    dimension_gain: dict[str, int] = {k: 0 for k in MAX_ACHIEVABLE}

    # Sort evidence by severity (warn/error first) so higher-priority items get considered first.
    sorted_evidence = sorted(
        evidence,
        key=lambda e: (e.severity != "error", e.severity != "warn", abs(e.points_delta or 0)),
        reverse=False,
    )

    for item in sorted_evidence:
        if item.points_delta != 0:
            continue  # only missed points (warnings)
        rule_id = item.rule_id
        effort_key = EFFORT_BY_RULE.get(rule_id, "rewrite_bullet")
        effort = EFFORT_MINUTES[effort_key]
        gain = SPECIFIC_GAINS.get(rule_id, 10 if item.severity in ("warn", "error") else 5)
        if gain == 0:
            continue
        dim = item.dimension
        remaining = dimension_cap[dim] - dimension_gain[dim]
        if remaining <= 0:
            continue
        actual_gain = min(gain, remaining)
        dimension_gain[dim] += actual_gain
        if actual_gain >= 12:
            priority = "high"
        elif actual_gain >= 6:
            priority = "medium"
        else:
            priority = "low"
        # Include the line snippet in the message so users know which line to fix.
        message = item.message
        if item.snippet:
            message = f"{item.message} ({item.snippet[:60]}...)"
        wins.append(
            FixSuggestion(
                check_id=rule_id,
                dimension=dim,
                message=message,
                score_gain=actual_gain,
                effort_minutes=effort,
                priority=priority,
            )
        )

    wins.sort(
        key=lambda w: (w.score_gain / max(w.effort_minutes, 1), w.score_gain),
        reverse=True,
    )
    total_projected = sum(w.score_gain for w in wins)
    return wins[:5], total_projected


def assemble_report(
    document: ParsedDocument,
    job_description: str = "",
    *,
    analyzer: Analyzer | None = None,
    sample: bool = False,
    job_descriptions: list[dict] | None = None,
    profile: str | None = None,
) -> ReportRecord:
    profile_cfg = None
    if profile:
        profiles_path = Path(__file__).resolve().parents[2] / "data" / "profiles.json"
        try:
            profiles = json.loads(profiles_path.read_text(encoding="utf-8"))
            profile_cfg = profiles.get("profiles", {}).get(profile)
        except (OSError, json.JSONDecodeError):
            profile_cfg = None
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
    rules = score_rules(document, review.sections, profile_cfg=profile_cfg)
    consistency_checks, consistency_evidence = check_consistency(document, review.sections)
    overall, subscores = combine_scores(rules.subscores, review.judgments())
    all_evidence = [*rules.evidence, *consistency_evidence]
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
            evidence_text = "\n".join(
                line
                for category, lines in review.sections.blocks.items()
                if category != "contact"
                for line in lines
            )
            # Fall back to the source when rules could not identify headings.
            evidence_text = evidence_text or document.text
            missing = [term for term in terms if not _mentions(evidence_text, term)]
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
    quick_wins, _projected_gain = build_quick_wins(all_evidence, subscores)
    skill_audit = build_skill_audit(review.sections)
    skim_summary = build_skim_summary(document, review.sections)
    ats_simulations = build_ats_simulation(document, review.sections)
    jd_results = (
        build_jd_results(document, review.sections, job_descriptions) if job_descriptions else None
    )
    interview_questions = build_interview_questions(
        review.sections, skill_audit, consistency_checks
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
        parsed_text=document.text,
        evidence=all_evidence,
        consistency_checks=consistency_checks,
        quick_wins=quick_wins,
        skill_audit=skill_audit,
        skim_summary=skim_summary,
        ats_simulations=ats_simulations,
        jd_results=jd_results,
        profile_used=profile,
        interview_questions=interview_questions,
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
