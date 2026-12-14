import re
from io import BytesIO
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.platypus import Flowable, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from app.services.parser import clean_text
from app.services.report import ReportRecord

PHONE_RE = re.compile(r"(\+?\d[\d\s\-()]{7,}\d)")
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")


def redact_pii_text(text: str) -> str:
    """Mask PII in text for export."""
    text = EMAIL_RE.sub("[email redacted]", text)
    text = PHONE_RE.sub("[phone redacted]", text)
    return text


NAVY = colors.HexColor("#10263a")
TEAL = colors.HexColor("#00685b")
TEXT = colors.HexColor("#263a4b")
SLATE = colors.HexColor("#4c6476")
BG = colors.HexColor("#eaf4f4")


def export_pdf(record: ReportRecord, redact_pii: bool = False) -> BytesIO:
    report = record.report
    if redact_pii and report.parsed_text:
        report.parsed_text = redact_pii_text(report.parsed_text)
    buffer = BytesIO()
    document = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=46,
        rightMargin=46,
        topMargin=44,
        bottomMargin=48,
        title="Resume Evaluation",
        author="ResumeLens",
        pageCompression=1,
    )
    body = ParagraphStyle(
        "body",
        fontName="Helvetica",
        fontSize=10,
        leading=15,
        textColor=TEXT,
        alignment=TA_LEFT,
        spaceAfter=7,
        splitLongWords=1,
    )
    title = ParagraphStyle(
        "title",
        parent=body,
        fontName="Helvetica-Bold",
        fontSize=27,
        leading=33,
        textColor=NAVY,
        spaceAfter=7,
    )
    small = ParagraphStyle("small", parent=body, fontSize=9, leading=13, textColor=SLATE)
    heading = ParagraphStyle(
        "heading",
        parent=body,
        fontName="Helvetica-Bold",
        fontSize=14,
        leading=20,
        textColor=TEAL,
        spaceBefore=14,
        keepWithNext=True,
    )
    section = ParagraphStyle("section", parent=body, fontName="Helvetica-Bold", keepWithNext=True)

    def text(value: str, style: ParagraphStyle = body) -> Paragraph:
        return Paragraph(escape(clean_text(value)).replace("\n", "<br/>"), style)

    labels = {
        "sample": "SAMPLE DATA / RULES ONLY",
        "rules": "RULES ONLY",
        "partial": "PARTIAL AI REVIEW",
        "ai": "AI + RULES",
    }
    flow: list[Flowable] = [
        text(f"RESUMELENS / {labels[record.mode]}", small),
        text("Resume evaluation", title),
        text(f"Overall score: {report.overall}/100  |  {report.created_at:%Y-%m-%d %H:%M UTC}"),
    ]
    for warning in record.warnings:
        flow.append(text(warning, small))
    rows = [
        [text(key.upper(), small) for key in report.subscores.model_dump()],
        [text(str(value), section) for value in report.subscores.model_dump().values()],
    ]
    table = Table(
        rows,
        colWidths=[document.width / 5] * 5,
        style=TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), BG),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("TOPPADDING", (0, 0), (-1, -1), 8),
            ]
        ),
    )
    flow += [Spacer(1, 5), table, text("Prioritized rewrites", heading)]
    if not report.suggestions:
        flow.append(text("No evidence-backed rewrite was identified."))
    for index, item in enumerate(report.suggestions, 1):
        flow += [
            text(f"{index}. {item.priority.upper()} / {item.section.upper()}", section),
            text(f"Original: {item.original}"),
            text(f"Why: {item.issue}"),
            text(f"Rewrite: {item.rewrite}"),
        ]
        if item.placeholders:
            flow.append(
                text(
                    "Replace placeholders only with verified details: "
                    + ", ".join(item.placeholders),
                    small,
                )
            )
    flow.append(text("Skills inventory", heading))
    for key, values in report.skills.model_dump().items():
        flow.append(text(f"{key.title()}: {', '.join(values) or 'None identified'}"))
    flow.append(text("Structure & ATS checks", heading))
    for note in record.structure_notes:
        flow.append(text(note))
    for issue in report.ats_issues or [
        "No basic ATS issues were flagged. This is not a commercial ATS result."
    ]:
        flow.append(text(issue))
    if report.evidence:
        flow.append(text("Why this score — evidence breakdown", heading))
        by_dim: dict[str, list] = {}
        for item in report.evidence:
            by_dim.setdefault(item.dimension, []).append(item)
        for dim in ["content", "structure", "skills", "impact", "ats"]:
            items = by_dim.get(dim, [])
            if not items:
                continue
            total = sum(item.points_delta for item in items)
            flow.append(text(f"{dim.title()}: {total}/100", section))
            for item in items:
                flow.append(
                    text(
                        f"  {item.rule_id}: {item.message} ({item.points_delta:+d} pts)",
                        body,
                    )
                )
    if report.jd_match is not None:
        flow += [
            text("Job description keyword match", heading),
            text(f"Match: {report.jd_match.score}%"),
            text(
                "Missing: "
                + (", ".join(report.jd_match.missing_skills) or "No extracted terms were missing.")
            ),
        ]
    document.build(flow)
    buffer.seek(0)
    return buffer
