from io import BytesIO
from pathlib import Path

import pytest

from app import create_app

SAMPLES = Path(__file__).resolve().parents[1] / "eval" / "samples"


def test_health() -> None:
    client = create_app({"TESTING": True}).test_client()
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json == {"status": "ok"}


@pytest.mark.parametrize(
    ("filename", "content", "mime", "code"),
    [
        ("a.txt", b"text", "text/plain", "file_type"),
        ("a.pdf", b"text", "application/pdf", "file_type"),
        ("a.pdf", b"%PDF-1.7\n", "text/plain", "file_type"),
        ("a.pdf", b"", "application/pdf", "empty_file"),
        ("a.pdf", b"%PDF-1.7\nbroken", "application/pdf", "unreadable_file"),
        ("a.pdf", b"x" * (5 * 1024**2 + 1), "application/pdf", "file_size"),
        ("a.pdf", b"x" * (6 * 1024**2), "application/pdf", "file_size"),
    ],
)
def test_invalid_upload(filename: str, content: bytes, mime: str, code: str) -> None:
    client = create_app({"TESTING": True}).test_client()
    response = client.post("/api/evaluate", data={"file": (BytesIO(content), filename, mime)})
    assert response.status_code == 400
    assert response.json["error"]["code"] == code


def test_sample_data_lookup_deletion_and_headers() -> None:
    client = create_app({"TESTING": True, "GROQ_API_KEY": ""}).test_client()
    sample = client.post("/api/demo/developing")
    assert sample.status_code == 200 and sample.headers["X-Report-Mode"] == "sample"
    assert "SAMPLE data" in sample.headers["X-Report-Warnings"]
    location = f"/api/report/{sample.json['id']}"
    get = client.get(location)
    assert get.json == sample.json and get.headers["Cache-Control"] == "no-store"
    assert client.delete(location).status_code == 204
    assert client.get(location).status_code == 404


def test_rate_limit_and_cross_site() -> None:
    app = create_app({"TESTING": True, "GROQ_API_KEY": "", "EVAL_PER_MIN": 1})
    client = app.test_client()
    assert (
        client.post("/api/evaluate", headers={"Origin": "https://example.invalid"}).status_code
        == 403
    )
    assert client.post("/api/evaluate").status_code == 400
    assert client.post("/api/evaluate").status_code == 429


def test_rules_fallback_on_upload() -> None:
    client = create_app({"TESTING": True, "GROQ_API_KEY": ""}).test_client()
    with (SAMPLES / "SAMPLE_resume_01.pdf").open("rb") as file:
        response = client.post(
            "/api/evaluate",
            data={"file": (file, "resume.pdf"), "job_description": "Python and Docker"},
        )
    assert response.status_code == 200 and response.headers["X-Report-Mode"] == "rules"
    assert response.json["jd_match"] == {"score": 50, "missing_skills": ["Docker"]}


def test_demo_pdf_text_and_openapi() -> None:
    import pdfplumber

    client = create_app({"TESTING": True, "GROQ_API_KEY": ""}).test_client()
    assert client.get("/").status_code == 200
    assert client.get("/docs").status_code == 200
    openapi = client.get("/openapi.json").json
    assert "/api/report/{report_id}/pdf" in openapi["paths"]
    sample = client.post("/api/demo/developing").json
    response = client.get(f"/api/report/{sample['id']}/pdf")
    assert response.status_code == 200 and response.mimetype == "application/pdf"
    assert response.headers["Cache-Control"] == "no-store"
    with pdfplumber.open(BytesIO(response.data)) as pdf:
        text = " ".join(page.extract_text() for page in pdf.pages)
    assert "SAMPLE DATA / RULES ONLY" in text and "[add metric]" in text


def test_expired_report_cannot_be_read_or_exported() -> None:
    client = create_app({"TESTING": True, "GROQ_API_KEY": "", "REPORT_TTL": 0}).test_client()
    report_id = client.post("/api/demo/strong").json["id"]
    assert client.get(f"/api/report/{report_id}").status_code == 404
    assert client.get(f"/api/report/{report_id}/pdf").status_code == 404
