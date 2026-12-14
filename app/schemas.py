from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

Score = Annotated[int, Field(ge=0, le=100, strict=True)]


class Schema(BaseModel):
    model_config = ConfigDict(extra="forbid", validate_assignment=True)


class Evidence(Schema):
    dimension: Literal["content", "structure", "skills", "impact", "ats"]
    rule_id: str
    points_delta: int
    line_start: int | None = None
    line_end: int | None = None
    snippet: str | None = None
    message: str
    severity: Literal["info", "warn", "error"] = "info"


class Experience(Schema):
    title: str
    company: str
    start: str | None = None
    end: str | None = None
    bullets: list[str]
    headers: list[str] = []


class Education(Schema):
    degree: str
    institution: str
    year: str | None = None


class Project(Schema):
    name: str
    bullets: list[str]
    headers: list[str] = []


class ResumeProfile(Schema):
    name: str | None = None
    email: str | None = None
    phone: str | None = None
    summary: str | None = None
    experience: list[Experience]
    education: list[Education]
    projects: list[Project]
    skills: list[str]
    certifications: list[str]


class SubScores(Schema):
    content: Score
    structure: Score
    skills: Score
    impact: Score
    ats: Score


class Suggestion(Schema):
    priority: Literal["high", "medium", "low"]
    section: str
    original: str
    issue: str
    rewrite: str
    placeholders: list[str]


class SkillGroups(Schema):
    technical: list[str]
    tools: list[str]
    soft: list[str]


class JDMatch(Schema):
    score: Score
    missing_skills: list[str]


class ConsistencyCheck(Schema):
    check_id: str
    dimension: Literal["content", "structure", "skills", "impact", "ats"]
    message: str
    severity: Literal["info", "warn", "error"] = "info"
    line_start: int | None = None
    line_end: int | None = None
    snippet: str | None = None


class FixSuggestion(Schema):
    check_id: str
    dimension: Literal["content", "structure", "skills", "impact", "ats"]
    message: str
    score_gain: int
    effort_minutes: int
    priority: Literal["high", "medium", "low"]


class SkillProof(Schema):
    skill: str
    category: Literal["technical", "tools", "soft"]
    status: Literal["proven", "mentioned", "unsupported"]
    evidence_line: str | None = None
    suggestion: str | None = None


class SkimItem(Schema):
    what: str
    where: Literal["top_third", "middle", "bottom"]
    confidence: Literal["high", "medium", "low"]


class SkimResult(Schema):
    score: Score
    seen_first: list[SkimItem]
    missing_or_buried: list[str]
    summary: str


class ATSProfileSchema(Schema):
    profile: Literal["strict", "standard", "lenient"]
    safety_score: Score
    extracted_text_preview: str
    sections_detected: list[str]
    parse_failures: list[str]


class ATSSimulationResult(Schema):
    profiles: list[ATSProfileSchema]


class JDResult(Schema):
    title: str | None = None
    company: str | None = None
    match_score: Score
    matched_skills: list[str]
    missing_skills: list[str]
    match_type: Literal["exact", "alias", "fuzzy"]
    stuffing_detected: bool
    stuffing_reason: str | None = None
    suggestions: list[str]


class InterviewQuestion(Schema):
    category: Literal["project", "skill", "metric", "gap", "technical"]
    question: str
    hint: str | None = None
    trigger_line: str | None = None


class Report(Schema):
    id: str
    overall: Score
    subscores: SubScores
    skills: SkillGroups
    suggestions: list[Suggestion]
    ats_issues: list[str]
    jd_match: JDMatch | None = None
    created_at: datetime
    parsed_text: str | None = None
    evidence: list[Evidence] | None = None
    consistency_checks: list[ConsistencyCheck] | None = None
    quick_wins: list[FixSuggestion] | None = None
    skill_audit: list[SkillProof] | None = None
    skim_summary: SkimResult | None = None
    ats_simulations: ATSSimulationResult | None = None
    jd_results: list[JDResult] | None = None
    profile_used: str | None = None
    interview_questions: list[InterviewQuestion] | None = None


ShortText = Annotated[str, Field(min_length=1, max_length=180)]


class SkillsReview(Schema):
    technical: list[ShortText] = Field(max_length=30)
    tools: list[ShortText] = Field(max_length=30)
    soft: list[ShortText] = Field(max_length=30)
    relevance: Score


class SectionHeading(Schema):
    label: ShortText
    section: Literal["summary", "experience", "education", "projects", "skills", "certifications"]


class StructureReview(Schema):
    observations: list[ShortText] = Field(max_length=8)
    clarity: Score
    headings: list[SectionHeading] = Field(max_length=10)


class ExperienceReview(Schema):
    clarity: Score
    relevance: Score
    suggestions: list[Suggestion] = Field(max_length=8)


class ATSReview(Schema):
    clarity: Score
    issues: list[ShortText] = Field(max_length=8)


class JDReview(Schema):
    required_skills: list[ShortText] = Field(max_length=30)
