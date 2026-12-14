from pathlib import Path

import pytest
from werkzeug.datastructures import FileStorage

from app.services.parser import parse_upload
from app.services.sections import detect_sections

ROOT = Path(__file__).resolve().parents[1] / "eval/samples"


@pytest.mark.parametrize("i", [1, 2, 3, 6, 7, 10])
def test_sections_on_samples(i: int) -> None:
    path = ROOT / f"SAMPLE_resume_{i:02d}{'.pdf' if i % 2 else '.docx'}"
    with path.open("rb") as stream:
        document = parse_upload(FileStorage(stream, path.name), 5 * 1024**2)
    result = detect_sections(document.text)
    profile = result.profile
    assert profile.name == f"SAMPLE Candidate {i:02d}"
    assert profile.experience[0].company == "Fictional Studio"
    if i <= 5:
        expected = {"summary", "experience", "education", "projects", "skills"}
        if i % 2:
            expected.add("certifications")
        assert result.headings == expected
        assert profile.email == f"sample{i}@example.invalid"
        assert profile.phone == f"+1 202 555 01{i:02d}"
        assert profile.education[0].year == "2025"
        assert profile.experience[0].start == "2023"
        assert len(profile.projects[0].bullets) == 1
    else:
        assert result.headings == (
            {"summary", "experience", "skills"} if i % 2 else {"summary", "experience"}
        )
        assert not profile.email and not profile.education


def test_inline_alias_and_no_invented_company() -> None:
    profile = detect_sections(
        "Technical Skills: Python; SQL\nWork experience:\n- Wrote tests"
    ).profile
    assert profile.skills == ["Python", "SQL"]
    assert profile.experience[0].company == ""
    assert profile.experience[0].bullets == ["Wrote tests"]


def test_date_range_is_not_treated_as_a_phone_number() -> None:
    profile = detect_sections(
        "SAMPLE Candidate\n2023 - 2024\nExperience\nDeveloper | Fictional Studio\n- Built tests"
    ).profile
    assert profile.phone is None


def test_multicolumn_pdf_preserves_sections_and_wrapped_evidence() -> None:
    from io import BytesIO

    from reportlab.pdfgen.canvas import Canvas

    stream = BytesIO()
    pdf = Canvas(stream)
    pdf.drawString(45, 802, "SAMPLE Candidate")
    left = [
        "Career History",
        "Data Analyst",
        "Fictional Labs",
        "Jan 2023 - Present",
        "- Built an inventory pipeline",
        "and cut review time by 25%",
        "- Wrote SQL checks",
    ]
    right = [
        "Skills and Tools",
        "Python, SQL",
        "Academic Qualifications",
        "BS Computing",
        "Imaginary University",
        "2022",
    ]
    for x, lines in ((45, left), (355, right)):
        for row, line in enumerate(lines):
            pdf.drawString(x, 760 - row * 21, line)
    pdf.showPage()
    pdf.save()
    stream.seek(0)
    document = parse_upload(FileStorage(stream, "SAMPLE_two_columns.pdf"), 5 * 1024**2)
    profile = detect_sections(document.text).profile
    assert profile.skills == ["Python", "SQL"]
    assert [item.model_dump() for item in profile.education] == [
        {"degree": "BS Computing", "institution": "Imaginary University", "year": "2022"}
    ]
    assert len(profile.experience) == 1
    assert profile.experience[0].model_dump() == {
        "title": "Data Analyst",
        "company": "Fictional Labs",
        "start": "Jan 2023",
        "end": "Present",
        "bullets": ["Built an inventory pipeline and cut review time by 25%", "Wrote SQL checks"],
        "headers": ["Data Analyst", "Fictional Labs", "Jan 2023 - Present"],
    }


def test_docx_native_lists_employer_first_and_education_grouping() -> None:
    from io import BytesIO

    from docx import Document

    stream = BytesIO()
    document = Document()
    document.add_paragraph("SAMPLE Candidate")
    document.add_paragraph("Work History")
    document.add_paragraph("Imaginary Studio — Data Intern — 2023 to 2024")
    document.add_paragraph("Built 3 fixtures", style="List Bullet")
    document.add_paragraph("Frontend Developer")
    document.add_paragraph("Fictional Labs")
    document.add_paragraph("2024 — Present")
    document.add_paragraph("Reviewed browser reports", style="List Number")
    document.add_paragraph("Educational Background")
    for line in (
        "Imaginary University",
        "BS Computing",
        "2022",
        "Diploma in Software",
        "Fictional College 2020",
    ):
        document.add_paragraph(line)
    document.save(stream)
    stream.seek(0)
    parsed = parse_upload(FileStorage(stream, "SAMPLE_layout.docx"), 5 * 1024**2)
    profile = detect_sections(parsed.text).profile
    assert [(e.title, e.company, e.bullets) for e in profile.experience] == [
        ("Data Intern", "Imaginary Studio", ["Built 3 fixtures"]),
        ("Frontend Developer", "Fictional Labs", ["Reviewed browser reports"]),
    ]
    assert [(e.degree, e.institution, e.year) for e in profile.education] == [
        ("BS Computing", "Imaginary University", "2022"),
        ("Diploma in Software", "Fictional College", "2020"),
    ]
