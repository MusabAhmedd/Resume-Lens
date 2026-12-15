import json
import re
from threading import BoundedSemaphore
from urllib.parse import urlsplit

from flask import Blueprint, Response, current_app, make_response, request, send_file
from werkzeug.datastructures import FileStorage
from werkzeug.exceptions import RequestEntityTooLarge

from app.services.parser import ParsedDocument, UploadError, clean_text, parse_upload
from app.services.pdf_export import export_pdf
from app.services.report import (
    SAMPLES,
    Analyzer,
    RateLimit,
    ReportRecord,
    ReportStore,
    assemble_report,
    build_jd_results,
)
from app.services.rubric import combine_scores, score_rules
from app.services.sections import detect_sections

api = Blueprint("api", __name__)
SAMPLE_FILES = {"strong": "SAMPLE_resume_01.pdf", "developing": "SAMPLE_resume_guided.docx"}
SAMPLE_JD = "SAMPLE job description: Python, SQL, and Docker are required."


@api.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@api.app_errorhandler(RequestEntityTooLarge)
def oversized(_error: RequestEntityTooLarge) -> Response:
    return error_response("file_size", "The upload exceeds the request limits.", 400)


def error_response(code: str, message: str, status: int) -> Response:
    return make_response({"error": {"code": code, "message": message}}, status)


@api.before_request
def same_origin_writes() -> Response | None:
    if request.method not in {"POST", "DELETE"}:
        return None
    origin = request.headers.get("Origin")
    if request.headers.get("Sec-Fetch-Site") == "cross-site":
        return error_response("origin", "Cross-site submissions are not allowed.", 403)
    if origin:
        try:
            parsed = urlsplit(origin)
        except ValueError:
            return error_response("origin", "Invalid origin.", 403)
        if (
            parsed.netloc.casefold() != request.host.casefold()
            or parsed.scheme not in {"https", "http"}
            or parsed.scheme != request.scheme
        ):
            return error_response("origin", "Cross-site submissions are not allowed.", 403)
    return None


def _limited(name: str) -> Response | None:
    limiter: RateLimit = current_app.extensions[name]
    if limiter.allow(request.remote_addr or "unknown"):
        return None
    response = error_response("rate_limit", "Too many requests. Wait a minute and retry.", 429)
    response.headers["Retry-After"] = "60"
    return response


def _store() -> ReportStore:
    return current_app.extensions["reports"]


def _response(record: ReportRecord) -> Response:
    response = make_response(record.report.model_dump(mode="json"))
    response.headers["X-Report-Mode"] = record.mode
    response.headers["X-Report-Warnings"] = json.dumps(record.warnings, ensure_ascii=True)
    response.headers["X-Report-Structure"] = json.dumps(record.structure_notes, ensure_ascii=True)
    return response


def _publish(record: ReportRecord, save: bool = True) -> Response:
    if save:
        _store().put(record)
    return _response(record)


@api.post("/api/evaluate")
def evaluate() -> Response:
    limited = _limited("eval_limit")
    if limited is not None:
        return limited
    if request.mimetype != "multipart/form-data":
        return error_response("multipart_required", "Send the file as multipart/form-data.", 400)
    files = request.files.getlist("file")
    if len(files) != 1 or set(request.files) != {"file"}:
        return error_response(
            "missing_file", "Attach exactly one resume using the file field.", 400
        )
    fields = {"job_description", "ocr", "ai_consent", "save"}
    if set(request.form) - fields or any(len(request.form.getlist(key)) > 1 for key in fields):
        return error_response("invalid_fields", "Send at most one value per form field.", 400)
    analyzer: Analyzer | None = current_app.extensions["reviewer"]
    consent = request.form.get("ai_consent")
    if consent is not None and consent not in {"0", "1"}:
        return error_response("consent_invalid", "ai_consent must be 0 or 1.", 400)
    if analyzer is not None and consent is None:
        return error_response(
            "consent_required",
            "Send ai_consent=1 to allow configured provider analysis or ai_consent=0 for rules-only analysis.",
            400,
        )
    if consent != "1":
        analyzer = None
    raw_jd = request.form.get("job_description", "")
    if len(raw_jd) > 8000:
        return error_response(
            "jd_limit", "The job description must be at most 8,000 characters.", 400
        )
    ocr = request.form.get("ocr", "0")
    if ocr not in {"0", "1"}:
        return error_response("ocr_flag", "The ocr flag must be 0 or 1.", 400)
    save = request.form.get("save", "1")
    if save not in {"0", "1"}:
        return error_response("save_flag", "The save flag must be 0 or 1.", 400)
    slot: BoundedSemaphore = current_app.extensions["eval_slot"]
    if not slot.acquire(blocking=False):
        response = error_response("busy", "The evaluator is busy. Try again in a few seconds.", 429)
        response.headers["Retry-After"] = "5"
        return response
    try:
        try:
            document = parse_upload(
                files[0], current_app.config["MAX_UPLOAD"], allow_ocr=ocr == "1"
            )
        except UploadError as exc:
            return error_response(exc.code, str(exc), 400)
        finally:
            files[0].close()
        return _publish(
            assemble_report(document, clean_text(raw_jd), analyzer=analyzer),
            save=save == "1",
        )
    finally:
        slot.release()


@api.post("/api/rewrite-score")
def rewrite_score() -> Response:
    if request.mimetype != "application/json":
        return error_response("json_required", "Send JSON body.", 400)
    data = request.get_json(silent=True) or {}
    text = data.get("text", "")
    if not text or not any(c.isalnum() for c in text):
        return error_response("empty_text", "No readable text provided.", 400)
    jd = clean_text(data.get("job_description", ""))
    if len(jd) > 8000:
        return error_response(
            "jd_limit", "The job description must be at most 8,000 characters.", 400
        )
    document = ParsedDocument(text=text, kind="pdf", pages=1, has_tables=False)
    sections = detect_sections(document.text)
    rules = score_rules(document, sections)
    overall, subscores = combine_scores(rules.subscores, {})
    return make_response(
        {
            "overall": overall,
            "subscores": subscores.model_dump(mode="json"),
            "evidence": [e.model_dump(mode="json") for e in rules.evidence],
        }
    )


@api.post("/api/evaluate-multi")
def evaluate_multi() -> Response:
    if request.mimetype != "application/json":
        return error_response("json_required", "Send JSON body.", 400)
    data = request.get_json(silent=True) or {}
    text = data.get("text", "")
    if not text or not any(c.isalnum() for c in text):
        return error_response("empty_text", "No readable text provided.", 400)
    job_descriptions = data.get("job_descriptions", [])
    if not isinstance(job_descriptions, list) or len(job_descriptions) > 5:
        return error_response("jd_limit", "Send up to 5 job descriptions as a list.", 400)
    document = ParsedDocument(text=text, kind="pdf", pages=1, has_tables=False)
    sections = detect_sections(document.text)
    rules = score_rules(document, sections)
    overall, subscores = combine_scores(rules.subscores, {})
    jd_results = build_jd_results(document, sections, job_descriptions)
    return make_response(
        {
            "overall": overall,
            "subscores": subscores.model_dump(mode="json"),
            "jd_results": [r.model_dump(mode="json") for r in jd_results],
        }
    )


@api.post("/api/demo/<sample>")
def demo(sample: str) -> Response:
    limited = _limited("demo_limit")
    if limited is not None:
        return limited
    if sample not in SAMPLE_FILES:
        return error_response("not_found", "Sample not found.", 404)
    path = SAMPLES / SAMPLE_FILES[sample]
    with path.open("rb") as stream:
        document = parse_upload(FileStorage(stream, path.name), current_app.config["MAX_UPLOAD"])
    return _publish(assemble_report(document, SAMPLE_JD, sample=True))


def _find(report_id: str) -> ReportRecord | None:
    return _store().get(report_id) if re.fullmatch(r"[a-f0-9]{32}", report_id) else None


@api.get("/api/report/<report_id>")
def get_report(report_id: str) -> Response:
    record = _find(report_id)
    return (
        _response(record)
        if record
        else error_response("not_found", "Report not found or expired.", 404)
    )


@api.delete("/api/report/<report_id>")
def delete_report(report_id: str) -> Response:
    if not _store().delete(report_id):
        return error_response("not_found", "Report not found or expired.", 404)
    return make_response("", 204)


@api.get("/api/report/<report_id>/pdf")
def export_report(report_id: str) -> Response:
    limited = _limited("pdf_limit")
    if limited is not None:
        return limited
    record = _find(report_id)
    if not record:
        return error_response("not_found", "Report not found or expired.", 404)
    redact = request.args.get("redact_pii", "0")
    if redact not in {"0", "1"}:
        return error_response("redact_flag", "The redact_pii flag must be 0 or 1.", 400)
    return send_file(
        export_pdf(record, redact_pii=redact == "1"),
        mimetype="application/pdf",
        as_attachment=True,
        download_name="resume-evaluation.pdf",
        conditional=False,
        etag=False,
    )
