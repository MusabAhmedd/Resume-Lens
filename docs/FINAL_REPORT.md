# ResumeLens final project report

Date: 2026-11-20  
Project: ResumeLens â€” AI Resume Evaluator  
Scope: audit, completion, verification, documentation and clean submission packaging.

## 1. Audit summary

The repository already contained a coherent Flask/Jinja/LangChain application with rules-only fallback, five mocked AI stages, PDF/DOCX parsing, OCR, rubric scoring, JD matching, PDF export, tests, browser tests, Docker Compose, Render configuration and evidence files. The architecture was preserved rather than rewritten.

The audit found these actionable gaps:

1. The documented `pip install --require-hashes` path failed on Windows because the lockfile lacked the Windows-only `pytest` dependency `colorama`; `python-magic` also had no Windows DLL path.
2. Phone redaction/contact detection treated date ranges such as `2023 - 2024` as phone numbers, degrading AI input and risking a false ATS contact match.
3. Cross-site write protection compared host but not scheme.
4. Security headers lacked clickjacking protection and a permissions policy.
5. A libmagic failure could escape as an unhandled 500 instead of a structured upload error.
6. CI checked Prettier but not JavaScript syntax.
7. README lacked a project layout, end-to-end workflow diagram, troubleshooting guide and current-session test evidence.
8. No dedicated security audit, testing report or final delivery report existed.

## 2. Changes implemented

| Change | Files |
|---|---|
| Added `frame-ancestors`, `X-Frame-Options`, `Permissions-Policy`; retained docs-only inline-style CSP exception | `app/__init__.py` |
| Require matching scheme as well as host for POST/DELETE origins | `app/blueprints/api.py` |
| Return a clean `file_type` error if libmagic fails | `app/services/parser.py` |
| Replaced the permissive phone pattern with phone-shaped grouping so dates are preserved; improves contact detection and provider redaction | `app/services/sections.py`, `app/services/chains.py` |
| Added Windows lockfile support (`colorama`, `python-magic-bin` marker) | `requirements.in`, `requirements-dev.in`, `requirements*.txt` |
| Added JS syntax checks to CI | `.github/workflows/ci.yml` |
| Added tests for security headers, scheme mismatch, invalid form fields, date/phone separation, encrypted PDFs, PDF page limits and libmagic failure | `tests/` |
| Added project layout, workflow diagram, current evidence, troubleshooting and supporting-document links | `README.md` |
| Added this report, testing report, security audit and current evidence log | `docs/` |

## 3. Completed capabilities

- PDF and DOCX upload/parsing, including mixed scanned/searchable PDFs and opt-in Tesseract OCR.
- Rules-only scoring across Content, Structure, Skills, Impact and ATS.
- Five structured LangChain/Groq stages with typed Pydantic output, evidence filtering, retries, timeouts, 429 handling, partial fallback and rules-only operation without a key.
- Server-enforced AI consent when a provider is configured.
- JD term extraction and exact-term coverage/missing-skill reporting.
- Prioritized, source-grounded rewrites with approved placeholders only.
- Report charts, skills inventory, structure/ATS notes, PDF download, deletion, TTL and capacity eviction.
- Swagger UI/OpenAPI, security headers, responsive UI and accessible controls.
- Docker image, Compose runtime, Render manifest and CI workflow.

## 4. Verification

| Area | Result |
|---|---|
| Python tests on Linux/Python 3.11 (Docker) | 66 passed, including OCR |
| Python tests on Windows/Python 3.12 | 65 passed, 1 OCR skip |
| Ruff lint/format, JS syntax, Prettier | Passed |
| Deterministic evaluation | 30/30 scores in range; 75/75 pairwise wins; SD 0.00 |
| **Live Groq evaluation** | **RUN 2026-11-21**: 30/30 in range, 75/75 pairwise wins, 0 variance flags, 3 partial fallbacks; per-stage latency 0.2-2.8s |
| **Live Groq end-to-end API** | **RUN 2026-11-21**: `ai_consent=1` -> `X-Report-Mode: ai`; `0` -> rules-only; missing consent -> 400; demo never calls provider |
| Browser walkthrough (Flask and Compose) | Desktop, drag/drop, JD match, PDF, deletion, Swagger, 390 px mobile all passed |
| Docker build and health | Healthy; non-root UID 10001 |
| NPM/Python dependency audits | No known vulnerabilities in the tested lockfiles |

Details and raw evidence: [`docs/TESTING_REPORT.md`](TESTING_REPORT.md), [`docs/eval/session-2026-11-20.txt`](eval/session-2026-11-20.txt), [`docs/eval/session-2026-11-21.txt`](eval/session-2026-11-21.txt), and [`docs/SECURITY_AUDIT.md`](SECURITY_AUDIT.md).

## 5. Remaining limitations

- Live Groq quality, latency and quota behavior **were verified** on 2026-11-21 with a supplied key (30/30 in range, 75/75 pairwise wins, 0 variance flags). The model can still produce "partial" reports when a stage returns malformed structured output; the pipeline downgrades to rules for that stage rather than failing.
- No hosted CI or public deployment verification.
- No authentication; report IDs are temporary bearer capabilities.
- Single-process in-memory report store and limiter.
- Redaction is not anonymization; OCR/layout/PDF glyph handling remains approximate.
- No durable history/version comparison by design.
- Docker Compose build/health was not re-run in this session because Docker Desktop's Linux engine would not start in this sandbox; the Dockerfile, Compose file, health check and non-root runtime are unchanged from the 2026-11-20 evidence run.

These are documented rather than hidden. See [`docs/KNOWN_GAPS.md`](KNOWN_GAPS.md) and [`docs/SECURITY_AUDIT.md`](SECURITY_AUDIT.md).

## 6. Final run instructions

```bash
# Linux/macOS native
python3.11 -m venv .venv
source .venv/bin/activate
python -m pip install --require-hashes -r requirements-dev.txt
python -m flask --app app run

# Windows PowerShell native
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --require-hashes -r requirements-dev.txt
python -m flask --app app run

# Production-like container
docker compose up --build -d --wait
curl --fail http://127.0.0.1:8000/health

# Verification
ruff check .
ruff format --check .
python -m pytest -q
python -m eval.run_eval --mode rules --runs 3
npm ci --prefix tests/browser
node tests/browser/node_modules/playwright/cli.js install chromium
npm --prefix tests/browser test
```

Optional live AI: place `GROQ_API_KEY` in the local `.env` for Compose or export it in the shell, then use `ai_consent=1`. Never commit the key. Optional OCR requires Tesseract with `eng` trained data; the Docker image includes it.

