# ResumeLens testing report

Date: 2026-11-20  
Mode: rules-only (no `GROQ_API_KEY` supplied)  
Evidence log: [`docs/eval/session-2026-11-20.txt`](eval/session-2026-11-20.txt)

## Environments

| Environment | Version | Purpose |
|---|---|---|
| Windows host | Python 3.12.4, Node 20, Playwright 1.65.1 | Static checks, unit/integration tests, Flask browser run |
| Docker image | Python 3.11.18, Tesseract 5.3.0, libmagic | Target runtime, OCR, non-root and Compose smoke test |
| Evaluation corpus | 10 synthetic fixtures in `eval/samples/` | Deterministic score/ranking checks |

The project targets Python 3.11.18. The 3.12 run is a local compatibility check; the authoritative test run for the submission target is the Python 3.11 container run.

## Commands and results

| Check | Command | Result | Status |
|---|---|---|---|
| Python lint | `ruff check .` | All checks passed | PASS |
| Python formatting | `ruff format --check .` | 33 files already formatted | PASS |
| JS syntax | `node --check app/static/studio.js` and `docs.js` | No syntax errors | PASS |
| Python tests, Windows | `python -m pytest -q` | 65 passed, 1 skipped (OCR requires Tesseract) | PASS |
| Python tests, Linux 3.11 | `python -m pytest -q` with the dev lockfile in the Python 3.11 image | 66 passed, including local OCR | PASS |
| Deterministic evaluation | `python -m eval.run_eval --mode rules --runs 3` | 30/30 in range, 75/75 pairwise wins, SD 0.00 | PASS |
| Browser walkthrough, Flask | `RESUMELENS_URL=http://127.0.0.1:8000 npm --prefix tests/browser test` | 4/4 walkthrough groups passed | PASS |
| Browser walkthrough, Compose | `RESUMELENS_URL=http://127.0.0.1:8081 npm --prefix tests/browser test` | 4/4 walkthrough groups passed | PASS |
| Docker build/health | `docker compose up --build -d --wait` | Healthy container, `/health` returns 200 | PASS |
| Non-root runtime | `docker compose exec -T web id` | `uid=10001(resumelens)` | PASS |
| NPM dependency audit | `npm ci --prefix tests/browser` | 0 vulnerabilities | PASS |
| Python dependency audit | `pip-audit -r requirements.txt` and `requirements-dev.txt` | No known vulnerabilities | PASS |
| Live Groq | `python -m eval.run_eval --mode live --runs 3` with a supplied `GROQ_API_KEY` | 30/30 in range, 75/75 pairwise wins, 0 variance flags, 3 partial fallbacks | PASS |
| Live Groq end-to-end API | Server started with `GROQ_API_KEY` set; `ai_consent=1` -> `X-Report-Mode: ai`; `0` -> rules-only; missing consent -> 400; demo never calls provider | All four cases behaved as designed | PASS |
| Hosted Actions | GitHub Actions | Local workflow only; not run on GitHub | BLOCKED |
| Public Render deploy | Render Blueprint | Manifest inspected; no account/URL supplied | BLOCKED |

## Workflow coverage

| Workflow | Evidence | Status |
|---|---|---|
| Rules-only upload: parse -> sections -> rubric -> report -> PDF -> delete | `tests/test_api.py`, `tests/test_parser.py`, browser walkthrough | PASS |
| PDF and DOCX parsing, mixed/scanned PDFs, OCR opt-in, encrypted and oversized PDFs, DOCX archive limits | `tests/test_parser.py`; OCR live in Linux container | PASS |
| Job-description matching and missing-skill reporting | API tests, mocked AI tests, browser drag/drop + JD comparison | PASS |
| Invalid uploads, wrong types, empty/corrupt files, duplicate fields, bad flags, cross-site writes | `tests/test_api.py`, `tests/test_parser.py` | PASS |
| AI structured output, malformed/truncated JSON, timeouts, rate limits, partial fallback | `tests/test_chains_mock.py` | PASS (mocked provider) |
| Live AI stages (skills, structure, experience, ATS, JD match) | Live synthetic eval 2026-11-21; all five stages returned typed Pydantic output with evidence filtering | PASS |
| AI consent enforcement | `tests/test_api.py`, `tests/test_chains_mock.py` | PASS |
| Report TTL, eviction, deletion, PDF export, capability-ID lookup | `tests/test_api.py`, `tests/test_parser.py`, browser walkthrough | PASS |
| Concurrent uploads / busy response / slot release | `tests/test_api.py` | PASS |
| Responsive UI, keyboard skip link, drag/drop, Swagger, no console errors | `tests/browser/walkthrough.mjs` | PASS |

## Notes and limits

- The Windows OCR test is skipped because Tesseract is not installed on the host; the same test passes in the Docker image.
- Browser tests run against a rules-only server, which is the default and does not require a provider key.
- Mocked provider tests prove request shape, grounding, redaction, retries and fallbacks. Live Groq was additionally verified on 2026-11-21 (30/30 in range, 75/75 pairwise wins, 0 variance flags, 3 partial fallbacks) and via a live end-to-end API smoke test.
- Docker Compose used host port `8081` because port `8000` was occupied on the test machine. The application still listens on container port `8000`.
- Docker Compose build/health was not re-run in this session because Docker Desktop's Linux engine would not start in this sandbox; the Dockerfile, Compose file, health check and non-root runtime are unchanged from the 2026-11-20 evidence run.

