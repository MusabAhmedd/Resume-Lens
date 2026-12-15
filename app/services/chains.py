import json
import logging
import re
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from google.genai.errors import APIError
from groq import APIConnectionError, APIStatusError
from httpx import RequestError
from langchain_core.messages import SystemMessage
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.runnables import Runnable
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_google_genai.chat_models import (
    GoogleGenerativeAIError,
    GoogleRateLimitError,
)
from langchain_groq import ChatGroq
from langsmith import tracing_context
from pydantic import ValidationError

from app.schemas import ATSReview, ExperienceReview, JDReview, Schema, SkillsReview, StructureReview
from app.services.parser import ParsedDocument
from app.services.sections import BULLET, EMAIL, PHONE, Sections, detect_sections

LOGGER = logging.getLogger(__name__)
PROMPTS = Path(__file__).resolve().parents[1] / "prompts"
STAGES: dict[str, type[Schema]] = {
    "skills": SkillsReview,
    "structure": StructureReview,
    "experience": ExperienceReview,
    "ats": ATSReview,
    "jd_match": JDReview,
}
PLACEHOLDERS = {"[add metric]", "[add scope]", "[add outcome]"}
FILLER = re.compile(r"^(?:Was responsible for |Responsible for |I was |I |Was )", re.I)
MAX_REVIEW_CHARS = 12_000
MAX_RATE_LIMIT_WAIT = 60.0
PRIMARY_PROVIDER = {
    "skills": "groq",
    "structure": "groq",
    "experience": "gemini",
    "ats": "gemini",
    "jd_match": "groq",
}


class ProviderCooldown(Exception):
    """The current provider should be skipped for this stage."""


@dataclass
class Review:
    sections: Sections
    skills: SkillsReview | None = None
    structure: StructureReview | None = None
    experience: ExperienceReview | None = None
    ats: ATSReview | None = None
    jd_match: JDReview | None = None
    warnings: list[str] = field(default_factory=list)

    def judgments(self) -> dict[str, int]:
        raw = {
            "content": self.experience.relevance if self.experience else None,
            "structure": self.structure.clarity if self.structure else None,
            "skills": self.skills.relevance if self.skills else None,
            "impact": self.experience.clarity if self.experience else None,
            "ats": self.ats.clarity if self.ats else None,
        }
        return {key: value for key, value in raw.items() if value is not None}


def create_model(api_key: str, model: str) -> ChatGroq:
    return ChatGroq(
        model=model, api_key=api_key, temperature=0, timeout=8, max_retries=0, max_tokens=1800
    )


def create_gemini_model(api_key: str, model: str) -> ChatGoogleGenerativeAI:
    return ChatGoogleGenerativeAI(
        model=model,
        api_key=api_key,
        request_timeout=10,
        retries=0,
        max_tokens=1800,
    )


def redact_contacts(text: str) -> str:
    return PHONE.sub(
        lambda m: "[phone omitted]" if sum(c.isdigit() for c in m.group()) >= 8 else m.group(),
        EMAIL.sub("[email omitted]", text),
    )


def _raw_text(raw: object) -> str | None:
    content = getattr(raw, "content", None)
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = [
            block.get("text")
            for block in content
            if isinstance(block, dict)
            and block.get("type") == "text"
            and isinstance(block.get("text"), str)
        ]
        return "".join(parts) if parts else None
    return None


def _evidence_terms(terms: list[str], text: str) -> list[str]:
    seen: set[str] = set()
    result = []
    for term in terms:
        key = term.strip().casefold()
        if (
            key
            and key not in seen
            and re.search(rf"(?<!\w){re.escape(key)}(?!\w)", text.casefold())
        ):
            result.append(term.strip())
            seen.add(key)
    return result


def _safe_rewrites(
    review: ExperienceReview, text: str, additional_headings: dict[str, str]
) -> ExperienceReview:
    lines = {BULLET.sub("", line).strip() for line in text.splitlines() if BULLET.match(line)}
    normalized = detect_sections(text, additional_headings)
    lines.update(
        bullet
        for entry in (*normalized.profile.experience, *normalized.profile.projects)
        for bullet in entry.bullets
    )
    result = []
    for item in review.suggestions:
        original = item.original.strip()
        if original not in lines or len(original) > 400:
            continue
        markers = re.findall(r"\[[^\]]+\]", item.rewrite)
        if (
            set(markers) - PLACEHOLDERS
            or markers != item.placeholders
            or len(set(markers)) != len(markers)
        ):
            continue
        suffix = " ".join(markers)
        rewrite = item.rewrite.strip()
        if suffix and not rewrite.endswith(" " + suffix):
            continue
        core = rewrite[: -len(suffix)].strip() if suffix else rewrite
        allowed = {value.rstrip(" .").casefold() for value in (original, FILLER.sub("", original))}
        if core.rstrip(" .").casefold() not in allowed or (
            core.rstrip(" .").casefold() == original.rstrip(" .").casefold() and not suffix
        ):
            continue
        result.append(item)
    return ExperienceReview(clarity=review.clarity, relevance=review.relevance, suggestions=result)


class Reviewer:
    def __init__(
        self,
        model: ChatGroq | None,
        *,
        gemini_model: ChatGoogleGenerativeAI | None = None,
        sleep: Callable[[float], None] = time.sleep,
        request_spacing: float = 0,
        budget: float | None = None,
    ) -> None:
        self.sleep = sleep
        self.request_spacing = request_spacing
        self.budget = budget
        shared = (PROMPTS / "guardrails.md").read_text(encoding="utf-8")
        input_template = (PROMPTS / "input.md").read_text(encoding="utf-8")
        self.chains: dict[str, dict[str, Runnable]] = {}
        models = {"groq": model, "gemini": gemini_model}
        for stage, schema in STAGES.items():
            instructions = (PROMPTS / f"{stage}.md").read_text(encoding="utf-8")
            prompt = ChatPromptTemplate.from_messages(
                [SystemMessage(content=f"{shared}\n{instructions}"), ("human", input_template)]
            )
            self.chains[stage] = {}
            for provider, provider_model in models.items():
                if provider_model is not None:
                    self.chains[stage][provider] = prompt | provider_model.with_structured_output(
                        schema, method="json_schema", include_raw=True, strict=False
                    )

    def _providers(self, stage: str) -> list[str]:
        primary = PRIMARY_PROVIDER[stage]
        fallback = "gemini" if primary == "groq" else "groq"
        return [provider for provider in (primary, fallback) if provider in self.chains[stage]]

    def _run_provider(
        self, stage: str, provider: str, payload: str, deadline: float | None
    ) -> Schema | None:
        schema = STAGES[stage]
        for attempt in range(5):
            if deadline is not None and time.monotonic() >= deadline:
                break
            if self.request_spacing:
                self.sleep(self.request_spacing)
            started = time.monotonic()
            tokens = None
            parsed = None
            retry = True
            rate_limited = False
            delay = 2.0 * 2**attempt
            try:
                with tracing_context(enabled=False):
                    result = self.chains[stage][provider].invoke({"payload": payload})
                raw = result.get("raw")
                metadata = getattr(raw, "usage_metadata", None) or {}
                tokens = metadata.get("total_tokens")
                if result.get("parsing_error") is None and isinstance(result.get("parsed"), schema):
                    # LC parsers can recover a truncated JSON object. Do not accept it here.
                    raw_json = _raw_text(raw)
                    if raw_json is not None:
                        parsed = schema.model_validate(json.loads(raw_json))
            except (
                APIConnectionError,
                RequestError,
                json.JSONDecodeError,
                ValidationError,
            ):
                pass
            except APIStatusError as exc:
                rate_limited = exc.status_code == 429
                retry = exc.status_code in {408, 429} or exc.status_code >= 500
                if rate_limited:
                    try:
                        delay = max(delay, float(exc.response.headers.get("Retry-After", "0")))
                    except ValueError:
                        pass
            except APIError as exc:
                rate_limited = exc.code == 429
                retry = exc.code in {408, 429} or exc.code >= 500
                if rate_limited and exc.response is not None:
                    try:
                        delay = max(
                            delay,
                            float(exc.response.headers.get("Retry-After", "0")),
                        )
                    except ValueError:
                        pass
            except GoogleRateLimitError:
                rate_limited = True
            except GoogleGenerativeAIError:
                retry = False
            LOGGER.info(
                "provider=%s stage=%s attempt=%d elapsed_ms=%d tokens=%s ok=%s",
                provider,
                stage,
                attempt + 1,
                (time.monotonic() - started) * 1000,
                tokens,
                parsed is not None,
            )
            if parsed is not None:
                return parsed
            if not retry:
                break
            if rate_limited and (
                attempt == 4
                or delay >= MAX_RATE_LIMIT_WAIT
                or (deadline is not None and time.monotonic() + delay >= deadline)
            ):
                raise ProviderCooldown
            # Sleep between ALL retries, not just the first two
            if attempt < 4:
                if deadline is not None and time.monotonic() + delay >= deadline:
                    break
                self.sleep(delay)
        return None

    def _run(self, stage: str, payload: str, deadline: float | None) -> tuple[Schema | None, bool]:
        rate_limited = False
        for provider in self._providers(stage):
            try:
                output = self._run_provider(stage, provider, payload, deadline)
            except ProviderCooldown:
                rate_limited = True
                continue
            if output is not None:
                return output, False
        return None, rate_limited

    def analyze(self, document: ParsedDocument, job_description: str = "") -> Review:
        sections = detect_sections(document.text)
        review = Review(sections)
        redacted = redact_contacts(document.text)
        if sections.profile.name:
            redacted = redacted.replace(sections.profile.name, "[name omitted]", 1)
        redacted = redacted[:MAX_REVIEW_CHARS]
        if len(document.text) > MAX_REVIEW_CHARS:
            review.warnings.append(
                "The model reviewed only the start of this resume. Rules used the full text."
            )
        deadline = time.monotonic() + self.budget if self.budget else None
        additional_headings: dict[str, str] = {}
        for stage in STAGES:
            if stage == "jd_match" and not job_description.strip():
                continue
            data = (
                {"job_description": redact_contacts(job_description)}
                if stage == "jd_match"
                else {
                    "resume": redacted,
                    "page_count": document.pages,
                    "has_tables": document.has_tables,
                }
            )
            payload = (
                json.dumps(data, ensure_ascii=False).replace("<", "\\u003c").replace(">", "\\u003e")
            )
            output, rate_limited = self._run(stage, payload, deadline)
            if output is None:
                if rate_limited:
                    review.warnings.append(
                        f"The {stage.replace('_', ' ')} model review is rate-limited. Other stages continue."
                    )
                else:
                    review.warnings.append(
                        f"The {stage.replace('_', ' ')} model review is unavailable. Other checks still apply."
                    )
            elif isinstance(output, SkillsReview):
                seen: set[str] = set()
                for field_name in ("technical", "tools", "soft"):
                    terms = [
                        term
                        for term in _evidence_terms(getattr(output, field_name), redacted)
                        if term.casefold() not in seen
                    ]
                    seen.update(term.casefold() for term in terms)
                    setattr(output, field_name, terms)
                review.skills = output
            elif isinstance(output, StructureReview):
                review.structure = output
                additional_headings = {
                    heading.label: heading.section for heading in output.headings
                }
                review.sections = detect_sections(document.text, additional_headings)
            elif isinstance(output, ExperienceReview):
                review.experience = _safe_rewrites(output, redacted, additional_headings)
            elif isinstance(output, ATSReview):
                review.ats = output
            elif isinstance(output, JDReview):
                review.jd_match = JDReview(
                    required_skills=_evidence_terms(output.required_skills, job_description)
                )
        return review
