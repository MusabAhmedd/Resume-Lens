from app.services.parser import ParsedDocument
from app.services.rubric import combine_scores, score_rules
from app.services.sections import detect_sections

TEXT = """Sample Candidate
person@example.invalid | +1 202 555 0101
Summary: Developer
Experience
Developer | Fictional Co | 2023 - 2024
- Built dashboards for 12 users
- Helped customers
Education: BS | Fictional U | 2025
Projects
Class Project
- Wrote tests
Skills: Python, SQL, python"""


def test_hand_computed_scores() -> None:
    result = score_rules(ParsedDocument(TEXT, "pdf", 2, False), detect_sections(TEXT))
    assert result.structure_checks == {
        "contact": 10,
        "length": 10,
        "headings": 10,
        "date_format": 5,
    }
    assert result.subscores.model_dump() == dict(
        content=100, structure=100, skills=70, impact=50, ats=100
    )
    overall, blended = combine_scores(result.subscores, {"content": 60, "skills": 90})
    assert blended.model_dump() == dict(content=90, structure=100, skills=75, impact=50, ats=100)
    assert overall == 81  # 22.5 + 20 + 11.25 + 12.5 + 15 = 81.25


def test_mixed_dates_no_contact_and_overlong() -> None:
    text = "Experience\nRole | Org | 2023 - 2024/03\n- Responsible for tasks"
    result = score_rules(ParsedDocument(text, "pdf", 3, False), detect_sections(text))
    assert result.structure_checks == dict(contact=0, length=0, headings=0, date_format=0)
    assert result.subscores.model_dump() == dict(
        content=25, structure=25, skills=0, impact=0, ats=20
    )
    assert combine_scores(result.subscores, {})[0] == 14  # 6.25 + 5 + 3 = 14.25


def test_unrendered_docx_reweights_missing_page_count() -> None:
    sections = detect_sections(TEXT)
    result = score_rules(ParsedDocument(TEXT, "docx", None, True), sections)
    assert result.structure_checks["length"] == 0
    assert result.subscores.structure == 100
    assert result.subscores.ats == 90
    assert any("Tables" in warning for warning in result.ats_issues)
