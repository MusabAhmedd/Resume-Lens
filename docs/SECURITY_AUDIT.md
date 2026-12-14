# ResumeLens security and privacy audit

Date: 2026-11-20  
Scope: Flask application, API, document parser, AI boundary, report lifecycle, container and CI.  
Status: audit completed; live provider and hosted-deployment checks remain external blockers.

## Controls verified

| Area | Control | Evidence |
|---|---|---|
| Secrets | `GROQ_API_KEY` is read server-side from the environment, never rendered or sent to the browser. `.env` is ignored; `.env.example` contains blank values. | `app/config.py`, `.gitignore`, `.env.example` |
| AI consent | When a provider is configured, `/api/evaluate` requires `ai_consent=0` or `1`; only `1` invokes the reviewer. Missing/invalid/duplicate values are rejected. The guided SAMPLE never calls a provider. | `app/blueprints/api.py`, `tests/test_api.py`, `tests/test_chains_mock.py` |
| Prompt injection | Resume/JD data is JSON-encoded inside explicit untrusted-data delimiters; system prompts forbid following embedded instructions; typed outputs and evidence filters reject invented skills/rewrites. | `app/prompts/`, `app/services/chains.py`, mocked pipeline tests |
| Upload size/type | 5 MiB file cap plus multipart envelope, Flask content/form-part limits, extension + declared MIME + magic-byte checks, PDF signature check, DOCX ZIP structure checks. | `app/config.py`, `app/services/parser.py`, `tests/test_api.py`, `tests/test_parser.py` |
| Archive/resource limits | DOCX rejects >256 entries, >25 MiB expanded size, encryption flags and VBA projects. PDFs are limited to 12 pages; extracted text is capped. OCR is limited to four pages with timeouts. | `app/services/parser.py`, parser tests |
| Temporary files | Uploads are streamed to a `TemporaryFile` and removed by context cleanup. Filenames are never used as filesystem paths. | `app/services/parser.py` |
| Report access | Reports are addressed by 32-hex capability IDs; only `/api/report/<id>` reads/deletes/exports. IDs are not enumerable. | `app/blueprints/api.py`, `tests/test_api.py` |
| Data retention | In-memory store has a 15-minute TTL and 128-report cap; restart clears reports. No database, history, or persistent uploaded data. | `app/config.py`, `app/services/report.py` |
| Rate limiting | Per-client and global limits for evaluations, demos and PDF exports; one concurrent evaluation slot. | `app/blueprints/api.py`, rate-limit and concurrency tests |
| Cross-site writes | POST/DELETE reject cross-site `Origin`/`Sec-Fetch-Site` submissions. Host **and** scheme must match the request. | `app/blueprints/api.py`, `tests/test_api.py` |
| Response headers | `X-Frame-Options: DENY`, `Content-Security-Policy` with `frame-ancestors 'none'`, `X-Content-Type-Options`, `Referrer-Policy`, `Permissions-Policy`, and `Cache-Control: no-store` for non-static responses. | `app/__init__.py`, `tests/test_api.py` |
| Output escaping | Browser rendering uses `textContent`/DOM construction, not HTML injection. PDF text is escaped before ReportLab markup. | `app/static/studio.js`, `app/services/pdf_export.py` |
| Email/phone exposure | Email and phone patterns are masked before provider calls; date ranges are no longer misclassified as phone numbers. This is redaction, not anonymization. | `app/services/chains.py`, `app/services/sections.py`, `tests/test_chains_mock.py` |
| Dependency hygiene | Hash-locked installs; `npm ci` and `pip-audit` reported no known vulnerabilities on the tested lockfiles. | `requirements*.txt`, `docs/eval/session-2026-11-20.txt` |
| Container | Non-root UID 10001, read-only root filesystem, `tmpfs /tmp`, `cap_drop: ALL`, `no-new-privileges`, health check. | `Dockerfile`, `docker-compose.yml`, Compose evidence |

## Residual risks and explicit limitations

1. **Request logs can contain capability IDs.** Gunicorn/proxy access logs may record `/api/report/<id>` paths. Operators must disable URL logging or redact report IDs; the application only guarantees that its own application logs omit prompts, resume text, raw model output, and contact details.
2. **Redaction is not anonymization.** Names, employers, dates, and other personal details may still reach Groq when consent is `1`. The UI tells users to review their file/JD before submitting.
3. **No authentication or durable access control.** Report IDs are bearer capabilities by design. Anyone with an ID can read/export/delete until expiry. Do not share or log them.
4. **Single-worker memory model.** The store and limiter are process-local. Multiple workers or instances would break lookups and limits; a shared TTL store/limiter is required before scaling.
5. **Parser is bounded but not a sandbox.** pdfplumber, python-docx and Tesseract run in-process/alongside the app. A dedicated parser sandbox is a prerequisite for broad public uploads.
6. **OCR and PDF rendering are approximate.** English-only OCR can misread scans, and ReportLab's Helvetica font has limited non-Latin coverage.
7. **Live provider behavior is verified.** Live Groq was run on 2026-11-21 with a supplied key: 30/30 in-range scores, 75/75 pairwise wins, 0 variance flags, 3 partial fallbacks, plus a live end-to-end API smoke test confirming consent enforcement and mode headers. The key was supplied only via the process environment and never committed, logged, or exposed to the browser.
8. **Hosted deployment is unverified.** GitHub Actions and Render manifests are supplied but were not run against an external account in this session.
9. **Dependency audit is a point-in-time result.** Re-run `pip-audit` and `npm audit` after lockfile changes.

## Recommended production hardening

- Put the app behind a proxy that does not log capability IDs and forwards `X-Forwarded-For`/`Proto` only from a trusted hop (`TRUST_PROXY=1`).
- Replace the in-memory store/limiter with a shared short-TTL service before adding workers.
- Isolate document parsing (including OCR) in a separate, resource-limited process or container.
- Add persistent security monitoring and a secret manager; never place keys in build args or source.
- Re-run the live synthetic evaluation with a private key and record latency, quota and failure behavior.
