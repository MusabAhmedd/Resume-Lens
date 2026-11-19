from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

Score = Annotated[int, Field(ge=0, le=100, strict=True)]


class Schema(BaseModel):
    model_config = ConfigDict(extra="forbid", validate_assignment=True)


class Experience(Schema):
    title: str
    company: str
    start: str | None = None
    end: str | None = None
    bullets: list[str]


class Education(Schema):
    degree: str
    institution: str
    year: str | None = None


class Project(Schema):
    name: str
    bullets: list[str]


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


class Report(Schema):
    id: str
    overall: Score
    subscores: SubScores
    skills: SkillGroups
    suggestions: list[Suggestion]
    ats_issues: list[str]
    jd_match: JDMatch | None = None
    created_at: datetime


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
