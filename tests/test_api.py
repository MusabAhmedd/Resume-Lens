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


def test_security_headers_and_docs_csp() -> None:
    client = create_app({"TESTING": True, "GROQ_API_KEY": ""}).test_client()
    page = client.get("/")
    assert page.headers["X-Frame-Options"] == "DENY"
    assert page.headers["X-Content-Type-Options"] == "nosniff"
    assert page.headers["Referrer-Policy"] == "no-referrer"
    assert "camera=()" in page.headers["Permissions-Policy"]
    assert "frame-ancestors 'none'" in page.headers["Content-Security-Policy"]
    assert page.headers["Cache-Control"] == "no-store"
    docs = client.get("/docs")
    assert "style-src 'self' 'unsafe-inline'" in docs.headers["Content-Security-Policy"]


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
    # Matching host is not enough: an HTTP page must not write to an HTTPS origin.
    assert client.post("/api/evaluate", headers={"Origin": "https://localhost"}).status_code == 403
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
    assert "SAMPLE DATA / RULES ONLY" in text and (
        "[add metric]" in text or "[metric]" in text or "[X" in text
    )


def test_expired_report_cannot_be_read_or_exported() -> None:
    client = create_app({"TESTING": True, "GROQ_API_KEY": "", "REPORT_TTL": 0}).test_client()
    report_id = client.post("/api/demo/strong").json["id"]
    assert client.get(f"/api/report/{report_id}").status_code == 404
    assert client.get(f"/api/report/{report_id}/pdf").status_code == 404


@pytest.mark.parametrize(
    ("choice", "status", "code"),
    [
        (None, 400, "consent_required"),
        ("true", 400, "consent_invalid"),
        ("", 400, "consent_invalid"),
        ("0", 200, None),
    ],
)
def test_ai_consent_denies_provider_call(choice: str | None, status: int, code: str | None) -> None:
    from werkzeug.datastructures import MultiDict

    class DoNotCall:
        def analyze(self, *_args: object) -> None:
            pytest.fail("No provider calls without affirmative consent")

    client = create_app({"TESTING": True, "REVIEWER": DoNotCall()}).test_client()
    with (SAMPLES / "SAMPLE_resume_01.pdf").open("rb") as file:
        data = MultiDict([("file", (file, "resume.pdf"))])
        if choice is not None:
            data.add("ai_consent", choice)
        response = client.post("/api/evaluate", data=data)
    assert response.status_code == status
    if code:
        assert response.json["error"]["code"] == code
    else:
        assert response.headers["X-Report-Mode"] == "rules"


def test_invalid_form_fields_and_flags_are_rejected() -> None:
    client = create_app({"TESTING": True, "GROQ_API_KEY": ""}).test_client()
    with (SAMPLES / "SAMPLE_resume_01.pdf").open("rb") as file:
        extra = client.post(
            "/api/evaluate",
            data={"file": (file, "resume.pdf"), "unexpected": "value"},
        )
    assert extra.status_code == 400 and extra.json["error"]["code"] == "invalid_fields"
    with (SAMPLES / "SAMPLE_resume_01.pdf").open("rb") as file:
        long_jd = client.post(
            "/api/evaluate",
            data={"file": (file, "resume.pdf"), "job_description": "x" * 8001},
        )
    assert long_jd.status_code == 400 and long_jd.json["error"]["code"] == "jd_limit"
    with (SAMPLES / "SAMPLE_resume_01.pdf").open("rb") as file:
        bad_ocr = client.post(
            "/api/evaluate",
            data={"file": (file, "resume.pdf"), "ocr": "2"},
        )
    assert bad_ocr.status_code == 400 and bad_ocr.json["error"]["code"] == "ocr_flag"


def test_duplicate_consent_is_rejected() -> None:
    from werkzeug.datastructures import MultiDict

    client = create_app({"TESTING": True, "GROQ_API_KEY": ""}).test_client()
    with (SAMPLES / "SAMPLE_resume_01.pdf").open("rb") as file:
        response = client.post(
            "/api/evaluate",
            data=MultiDict(
                [("file", (file, "resume.pdf")), ("ai_consent", "0"), ("ai_consent", "1")]
            ),
        )
    assert response.status_code == 400 and response.json["error"]["code"] == "invalid_fields"


def test_concurrent_upload_is_rejected_without_a_second_analysis() -> None:
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event

    from flask import Response

    from app.services.chains import Review
    from app.services.parser import ParsedDocument
    from app.services.sections import detect_sections

    entered, release = Event(), Event()

    class BlockingReviewer:
        def analyze(self, document: ParsedDocument, job_description: str = "") -> Review:
            entered.set()
            assert release.wait(5), "Test did not release the analysis slot"
            return Review(detect_sections(document.text))

    app = create_app({"TESTING": True, "REVIEWER": BlockingReviewer()})

    def submit() -> Response:
        with (SAMPLES / "SAMPLE_resume_01.pdf").open("rb") as file:
            return app.test_client().post(
                "/api/evaluate", data={"file": (file, "resume.pdf"), "ai_consent": "1"}
            )

    with ThreadPoolExecutor(max_workers=1) as pool:
        first = pool.submit(submit)
        try:
            assert entered.wait(5)
            second = submit()
            assert second.status_code == 429 and second.json["error"]["code"] == "busy"
            assert second.headers["Retry-After"] == "5"
        finally:
            release.set()
        assert first.result(timeout=5).status_code == 200
    assert submit().status_code == 200


def test_report_store_evicts_oldest_when_at_capacity() -> None:
    client = create_app({"TESTING": True, "GROQ_API_KEY": "", "REPORT_LIMIT": 2}).test_client()
    ids = [client.post("/api/demo/strong").json["id"] for _ in range(3)]
    assert client.get(f"/api/report/{ids[0]}").status_code == 404
    assert all(client.get(f"/api/report/{key}").status_code == 200 for key in ids[1:])
