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
