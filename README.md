# ResumeLens · AI Resume Evaluator

**An Internee.pk internship deliverable.** ResumeLens helps applicants turn vague resume bullets into concrete, evidence-backed revisions. It accepts PDF and DOCX resumes, scores five dimensions, and shows a prioritized set of rewrites. With a Groq key, LangChain adds structured judgments and skill extraction. Without a key, the browser, rubric, sample demo, JD match, and PDF export still work; the report explicitly says **rules-only**.

**Verified locally:** Flask/Gunicorn, tests, headless Chromium walkthrough, offline evaluation, and Docker Compose. **Not run:** live Groq evaluation, Actions on GitHub, and a public Render deployment. No real Internee.pk data, policies, or contacts are included.

![ResumeLens studio with upload and guided SAMPLE](docs/screenshots/01-studio.png)

[Review screenshot](docs/screenshots/02-report.png) · [Mobile screenshot](docs/screenshots/03-mobile.png) · [Developing SAMPLE report](docs/sample-reports/SAMPLE_developing_report.pdf) · [Strong SAMPLE report](docs/sample-reports/SAMPLE_strong_report.pdf) · [Three-minute walkthrough](docs/DEMO_SCRIPT.md)

## Run the demo

With Docker Engine and Compose v2 installed:

```bash
docker compose up --build -d --wait
curl --fail http://127.0.0.1:8000/health
```

Open <http://127.0.0.1:8000/> and click **Run sample review**. No account, key, or upload is needed. `docker compose down` stops the app and clears its in-memory reports.

### Run without Docker

Install Python 3.11 and the system `libmagic` package (`libmagic1` or `libmagic1t64` on Debian/Ubuntu; `brew install libmagic` on macOS). Optionally install Tesseract with English trained data for scanned PDFs. Then:

```bash
python3.11 -m venv .venv
source .venv/bin/activate
python -m pip install --require-hashes -r requirements-dev.txt
python -m flask --app app run
```

The Flask development server opens <http://127.0.0.1:5000/>. For a server process use `gunicorn --bind 0.0.0.0:8000 --workers 1 --threads 4 --timeout 75 --no-control-socket 'app:create_app()'`.

## Features and stack

- **Upload and parse:** PDF via pdfplumber, DOCX via python-docx; bounded multipart request, extension, MIME, signature and DOCX package validation; source data in secure temporary storage. Optional local English OCR runs only with opt-in, on up to four image-only pages per PDF. If other pages contain searchable text, their text is preserved and the report identifies any unread scanned pages. Empty or unreadable files receive clear errors.
- **Review and score:** Typed Pydantic profile; section rules recognize some well-separated two-column layouts, wrapped bullets, native DOCX lists, and multi-line role/education records; evidence-checked model suggestions can recognize additional headings; LangChain LCEL stages for skills, structure, experience, ATS, and optional JD terms. Model output uses JSON Schema and Pydantic, with limited retries, timeouts, partial results, and token/latency metadata logs.
- **Use the report:** Flask factory and blueprints, Jinja2 and React-free browser JavaScript, native SVG charts, accessible form controls, skills and JD match, before/after bullets, PDF export via ReportLab, and immediate report removal.
- **Toolchain:** Python 3.11.18, Flask 3.1.3, LangChain Core 1.8.3, LangChain Groq 1.2.1, Groq SDK 1.7.0, Pydantic 2.14.4, pdfplumber 0.11.10, python-docx 1.2.0, ReportLab 5.1.0, pytest 9.2.0, pinned in `requirements*.in` and hash-locked in `requirements*.txt`. Node 20 is used only for Playwright and Prettier tooling, not the running app. Swagger UI is prebuilt, pinned and served from local static assets.

### Architecture

```mermaid
flowchart LR
    Browser[Jinja2 + vanilla JS] --> API[Flask API blueprint]
    Browser --> Docs[Swagger UI / OpenAPI]
    API --> Gate[Validation, rate limit, temp storage]
    Sample[Synthetic SAMPLE inputs] --> Parser
    Gate --> Parser[pdfplumber / python-docx / opt-in OCR]
    Parser --> Rules[Section rules + deterministic rubric]
    Parser --> Chain[LangChain LCEL + versioned prompts]
    Chain <-->|"when configured: redacted text / JSON Schema"| Groq[GroqCloud]
    Chain --> Assembly[Pydantic report assembly]
    Rules --> Assembly
    Assembly --> Memory[Bounded, expiring in-memory reports]
    Memory --> Browser
    Memory --> Export[ReportLab PDF]
```

| Area | Path |
|---|---|
| Flask factory, configuration and API/UI | `app/__init__.py`, `app/config.py`, `app/blueprints/` |
| Parsing, scoring, provider, report storage and export | `app/services/`, `app/schemas.py`, `app/prompts/` |
| UI and Swagger assets | `app/templates/`, `app/static/` |
| Tests, fixtures, labels and evaluator | `tests/`, `eval/`, `data/sample/` |
| Container, CI, deployment and evidence | `Dockerfile`, `docker-compose.yml`, `.github/workflows/ci.yml`, `render.yaml`, `docs/` |

## Enable live AI (GroqCloud)

Get a key from [GroqCloud](https://console.groq.com/keys) and check your [rate limits](https://console.groq.com/docs/rate-limits). `openai/gpt-oss-20b` is the model ID on GroqCloud. **No OpenAI API key, OpenAI billing, Gemini key, or Gemini SDK is used.** The model must support [Groq JSON Schema outputs](https://console.groq.com/docs/structured-outputs).

| Setting | Meaning |
|---|---|
| `GROQ_API_KEY` | Optional secret, server-side only. Unset or blank uses the deterministic local rubric. The guided SAMPLE never calls Groq. |
| `OPENAI_CHAT_MODEL` | Groq model ID; defaults to `openai/gpt-oss-20b`. The legacy name follows the brief, not the API provider. |
| `TRUST_PROXY` | Default `0`. Only enable when exactly one trusted proxy strips/replaces forwarding headers, and the app cannot be reached directly. |
| `HOST_PORT` | Optional Compose host port; default `8000`. |
| `PORT` | Container listener; set by the hosting environment. Compose uses `8000`. |

For Compose, copy `.env.example` to `.env`, add the key locally, and recreate the service. For a native run, export the key first. Do not paste the key in chat, commit it, expose it to the browser, or pass it as a Docker build argument. An AI-enabled server requires a per-upload `ai_consent` choice. `1` authorizes transmission of redacted resume/JD text to Groq; `0` keeps analysis local. The browser checkbox starts unchecked and sends `0` unless selected. Missing consent on an AI-enabled server is rejected. Redaction is not anonymization. API clients must obtain informed consent before setting `1`.

## API reference

Interactive docs: `/docs`. Machine-readable spec: `/openapi.json`. Error body: `{"error":{"code":"...","message":"..."}}`.

| Method and path | Behavior |
|---|---|
| `GET /health` | 200 liveness. It does not test Groq. |
| `POST /api/evaluate` | Multipart `file` (PDF/DOCX, up to 5 MiB), optional `job_description` (up to 8,000 chars) and `ocr` (`0` or `1`); `ai_consent` is required when the server has live AI (`1` authorize, `0` rules-only). Returns 200 `Report`, 400 invalid input or missing required consent, 403 cross-site, or 429 when limited/busy. |
| `POST /api/demo/{sample}` | `developing` and `strong` return labelled, rules-only synthetic reports. |
| `GET /api/report/{id}` | 200 `Report` or 404 missing/expired. IDs are unguessable capabilities; don't share or log them. |
| `GET /api/report/{id}/pdf` | 200 PDF attachment, 404 missing/expired, or 429. |
| `DELETE /api/report/{id}` | 204 when removed; 404 missing/expired. Does not delete downloaded copies. |

`X-Report-Mode` distinguishes `sample`, `rules`, `partial`, and `ai`. `X-Report-Warnings` and `X-Report-Structure` are JSON-encoded string arrays; they preserve the exact public `Report` body schema.

```bash
curl -sS -D - -F 'file=@data/sample/SAMPLE_resume_01.pdf;type=application/pdf' \
  -F 'job_description=Python and Docker are required.' -F 'ai_consent=0' \
  http://127.0.0.1:8000/api/evaluate
```

## Rubric

Each dimension produces a rule score from 0 to 100. For available model stages, fixed weights blend **judgment only** into the relevant dimension. Missing stages use rules alone. Overall is a weighted average, rounded half up.

| Dimension | Rule checks | Rule/model blend | Overall weight |
|---|---|---:|---:|
| Content | Summary 15, experience evidence 25, education 20, project evidence 20, explicit skills 10, consistent dates 10 | 75/25 | 25% |
| Structure | Email and phone 10, one–two PDF pages 10, at least three core headings 10, consistent date format 5, heading coverage up to 50, bullets 15 | 85/15 | 20% |
| Skills | Up to four listed skills at 15 each, skills plus bullets 25, skills heading 15 | 75/25 | 15% |
| Impact | Equal weight for action-verb starts and bullets containing a number | 85/15 | 25% |
| ATS | 20 per detected contact channel, 10 per core heading, 10 if no DOCX tables were detected | 85/15 | 15% |

DOCX length is unknown without a renderer; the remaining structure checks are normalized rather than treating it as a failed page check. A numeral is a heuristic signal, not evidence of meaningful impact. JD matching is an exact-term overlap score for extracted requirements, separate from the overall rubric. Rewrites only use known source lines or approved placeholders. Rules can remove a narrow first-person opening without replacing facts. Scores are guidance for editing, not predictions or hiring decisions.

## Test and evaluation evidence

```bash
ruff check . && ruff format --check . && python -m pytest -q
python -m eval.run_eval --mode rules --runs 3
```

| Check | Result and evidence |
|---|---|
| Python tests, including validation, OCR, rubric, retries and end-to-end upload with mocked model | **59 passed** from a fresh locked environment; [`docs/eval/revision.txt`](docs/eval/revision.txt) |
| Chromium walkthrough | Desktop and touch viewport passed: sample review, charts, drag/drop, JD match, PDF export, deletion, and Swagger; [`docs/eval/revision.txt`](docs/eval/revision.txt) |
| First offline ranking | **10/10** in-range scores; **25/25** strong-over-weak pairs; [`docs/eval/M6.txt`](docs/eval/M6.txt) |
| Three-run deterministic repeatability | **30/30** in range, **75/75** pairwise wins, all standard deviations **0.00**; [`docs/eval/M8.txt`](docs/eval/M8.txt) |
| Docker Compose | Health, non-root service, and a containerized browser walkthrough from a clean clone; [`docs/eval/revision-compose.txt`](docs/eval/revision-compose.txt) |
| Groq live quality, latency and variance | **NOT RUN**; no key available locally. [`docs/eval/revision-live.txt`](docs/eval/revision-live.txt) |
| Hosted Actions and Render | **NOT RUN**; workflow and deployment manifests supplied. See [`docs/DEPLOY.md`](docs/DEPLOY.md). |

Browser test with a running rules-only service on port `8000` (or set `RESUMELENS_URL`):

```bash
npm ci --prefix tests/browser
tests/browser/node_modules/.bin/playwright install --with-deps chromium
npm --prefix tests/browser test
```

To run the live synthetic eval, export `GROQ_API_KEY` privately, then run:

```bash
set -o pipefail
python -m eval.run_eval --mode live --runs 3 2>&1 | tee docs/eval/M5-live-local.txt
```

`--request-spacing` lets you adapt pacing to your quota. The script sends only the synthetic fixtures and a synthetic JD, checks labelled ranges and pairwise ranking, reports population SD per sample, and flags samples above five points. These small designed fixtures test the rubric; results do not generalize to real hiring pipelines. The full labelled corpus is under `eval/samples/`, and demo inputs under `data/sample/`. Real documents can be uploaded without code changes.

## Privacy, limitations and deployment

Upload filenames are not used for paths. Raw files are removed after parsing. Expiring reports are held in a single worker's memory for up to 15 minutes and can be deleted immediately. Reports may contain resume excerpts. Browser responses use `no-store`; application logs omit prompts, uploaded text, and raw model output. On an AI-enabled server, Groq's own data handling remains separate; don't submit sensitive data you cannot share. Replacing a result in the UI attempts to delete the previous one.

The English rules do not reconstruct complex visual layouts or check a proprietary ATS. OCR is imperfect and PDF export uses limited glyph coverage. Before scaling beyond one worker or running a broad public upload service, add a shared TTL store/rate limiter, a dedicated parser sandbox, and a proxy configured to avoid logging report IDs. Optional report history/version comparison is not implemented, to avoid persistent resume data.

[Deploy to Render](docs/DEPLOY.md) · [Assumptions](docs/ASSUMPTIONS.md) · [Known gaps and future work](docs/KNOWN_GAPS.md)
