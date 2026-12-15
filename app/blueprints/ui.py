from functools import lru_cache
from typing import Any

from flask import Blueprint, current_app, render_template
from werkzeug.datastructures import FileStorage

from app.blueprints.api import SAMPLE_FILES, SAMPLE_JD
from app.schemas import Report
from app.services.parser import ocr_available, parse_upload
from app.services.report import SAMPLES, assemble_report

ui = Blueprint("ui", __name__)


@lru_cache(maxsize=1)
def _preview() -> Report:
    path = SAMPLES / SAMPLE_FILES["developing"]
    with path.open("rb") as stream:
        document = parse_upload(FileStorage(stream, path.name), 5 * 1024**2)
    return assemble_report(document, SAMPLE_JD, sample=True).report


@ui.get("/")
def index() -> str:
    return render_template(
        "index.html",
        preview=_preview(),
        live=current_app.extensions["reviewer"] is not None,
        ocr=ocr_available(),
        ttl=current_app.config["REPORT_TTL"] // 60,
    )


@ui.get("/docs")
def docs() -> str:
    return render_template("docs.html")


@ui.get("/eval")
def eval_page() -> str:
    import json
    import subprocess
    from pathlib import Path

    result = subprocess.run(
        ["python", "-m", "eval.run_eval", "--mode", "rules", "--runs", "1"],
        capture_output=True,
        text=True,
        cwd=str(Path(__file__).resolve().parents[2]),
    )
    output = result.stdout
    # Parse the summary line
    summary = ""
    for line in output.splitlines():
        if "Range checks:" in line:
            summary = line.strip()
            break
    expected = json.loads(
        (Path(__file__).resolve().parents[2] / "eval" / "expected.json").read_text(encoding="utf-8")
    )
    return render_template("eval.html", eval_output=output, eval_summary=summary, expected=expected)


@ui.get("/openapi.json")
def openapi() -> dict[str, Any]:
    report = Report.model_json_schema(ref_template="#/components/schemas/{model}")
    models = report.pop("$defs", {})
    models["Report"] = report
    models["Error"] = {
        "type": "object",
        "required": ["error"],
        "properties": {
            "error": {
                "type": "object",
                "required": ["code", "message"],
                "properties": {"code": {"type": "string"}, "message": {"type": "string"}},
            }
        },
    }

    def content(schema: dict[str, Any], media: str = "application/json") -> dict[str, Any]:
        return {"content": {media: {"schema": schema}}}

    error = {
        "description": "Structured application error",
        **content({"$ref": "#/components/schemas/Error"}),
    }
    success = {
        "description": "Resume report. Keep the capability ID private.",
        **content({"$ref": "#/components/schemas/Report"}),
        "headers": {
            "X-Report-Mode": {
                "description": "sample, rules, partial, or ai",
                "schema": {"type": "string"},
            },
            "X-Report-Warnings": {
                "description": "JSON-encoded list of warnings",
                "schema": {"type": "string"},
            },
            "X-Report-Structure": {
                "description": "JSON-encoded list of structure observations",
                "schema": {"type": "string"},
            },
        },
    }
    report_id = {
        "name": "report_id",
        "in": "path",
        "required": True,
        "schema": {"type": "string", "pattern": "^[a-f0-9]{32}$"},
    }
    upload = {
        "type": "object",
        "required": ["file"],
        "properties": {
            "file": {
                "type": "string",
                "format": "binary",
                "description": "PDF or DOCX, limit 5 MiB",
            },
            "job_description": {"type": "string", "maxLength": 8000},
            "ai_consent": {
                "type": "string",
                "enum": ["0", "1"],
                "description": "Required on an AI-enabled server. 1 allows configured providers; 0 explicitly requests rules-only analysis.",
            },
            "ocr": {
                "type": "string",
                "enum": ["0", "1"],
                "description": "Opt in to local English OCR on scanned pages when available",
            },
        },
    }
    return {
        "openapi": "3.1.0",
        "info": {
            "title": "ResumeLens API",
            "version": "1.0.0",
            "description": "Temporary, capability-ID reports. Evaluation sends redacted text to configured providers only when ai_consent=1. Demo mode never calls an external provider.",
        },
        "servers": [{"url": "/"}],
        "components": {"schemas": models},
        "paths": {
            "/health": {
                "get": {
                    "summary": "Process liveness",
                    "responses": {
                        "200": {
                            "description": "Running",
                            **content(
                                {"type": "object", "properties": {"status": {"const": "ok"}}}
                            ),
                        }
                    },
                }
            },
            "/api/evaluate": {
                "post": {
                    "summary": "Upload and evaluate a resume",
                    "requestBody": {"required": True, **content(upload, "multipart/form-data")},
                    "responses": {"200": success, "400": error, "403": error, "429": error},
                }
            },
            "/api/demo/{sample}": {
                "post": {
                    "summary": "Evaluate a synthetic SAMPLE",
                    "parameters": [
                        {
                            "name": "sample",
                            "in": "path",
                            "required": True,
                            "schema": {"type": "string", "enum": ["strong", "developing"]},
                        }
                    ],
                    "responses": {"200": success, "403": error, "404": error, "429": error},
                }
            },
            "/api/report/{report_id}": {
                "parameters": [report_id],
                "get": {
                    "summary": "Get a temporary report",
                    "responses": {"200": success, "404": error},
                },
                "delete": {
                    "summary": "Delete a temporary report",
                    "responses": {"204": {"description": "Deleted"}, "403": error, "404": error},
                },
            },
            "/api/report/{report_id}/pdf": {
                "parameters": [report_id],
                "get": {
                    "summary": "Download the report as PDF",
                    "responses": {
                        "200": {
                            "description": "Report PDF",
                            **content({"type": "string", "format": "binary"}, "application/pdf"),
                        },
                        "404": error,
                        "429": error,
                    },
                },
            },
        },
    }
