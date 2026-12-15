# AGENTS.md

## Project

ResumeLens is a Flask 3.1 / Jinja2 / vanilla-JS resume evaluator. It must keep working without an LLM: both `GROQ_API_KEY` and `GEMINI_API_KEY` unset means deterministic rules-only reports. The only Python entrypoint is the `app:create_app()` factory; reports live in process memory, so the app assumes one worker/instance.

## Commands

Run from the repository root.

```bash
# setup (Python 3.11.18); OS libmagic is required, Tesseract is optional OCR
python3.11 -m venv .venv
source .venv/bin/activate
python -m pip install --require-hashes -r requirements-dev.txt

# development server -> http://127.0.0.1:5000
python -m flask --app app run

# full local verification order used by CI
ruff check .
ruff format --check .
python -m pytest -q
python -m eval.run_eval --mode rules --runs 3

# one test from the repo root (pytest pythonpath is "." in pyproject.toml)
python -m pytest tests/test_api.py::test_sample_data_lookup_deletion_and_headers -q
```

- Native runs read environment variables from the shell; only Compose reads `.env`. Copy `.env.example` for Compose.
- Browser tests need a running server on port 8000 (or set `RESUMELENS_URL`): `npm ci --prefix tests/browser`, install Playwright Chromium, then `npm --prefix tests/browser test`.
- CI also checks Prettier on `app/static/{studio.css,studio.js,docs.css,docs.js}` and `tests/browser/{package.json,walkthrough.mjs}`. There is no app JS build step; npm is only for those tools.
- Docker path: `docker compose up --build -d --wait` serves on `127.0.0.1:8000`; `docker compose down` clears in-memory reports.

## Architecture

- `app/blueprints/ui.py` serves the studio, Swagger UI, and the manually maintained `/openapi.json`. `app/blueprints/api.py` owns uploads, demos, capability IDs, rate limits, and PDF export.
- Core pipeline: `parse_upload` -> `detect_sections` + `score_rules` -> optional `Reviewer.analyze` -> `assemble_report` in `app/services/report.py`. The public Pydantic model is `Report` in `app/schemas.py`.
- AI stages are sequential LangChain chains. `STAGES` in `app/services/chains.py` maps stage name -> schema; each stage also needs `app/prompts/<stage>.md`. Shared prompts are `guardrails.md` and `input.md`; the combined request budget is 32 seconds. Groq handles skills, structure, and JD match; Gemini handles experience and ATS. A failed stage falls back to the other provider, then local rules, and produces `X-Report-Mode: partial`, not a failed request.
- `OPENAI_CHAT_MODEL` is a Groq model ID retained from the original brief; it is not an OpenAI model. Default: `openai/gpt-oss-20b`.
- With either provider key configured, `POST /api/evaluate` requires `ai_consent=0|1`; only `1` may call a provider. Never invoke a provider without it. The guided SAMPLE/demo is always local and rules-only.
- Model-proposed headings/rewrites are evidence-filtered: headings must exist in the resume, rewrites must match a source line and use only `[add metric]`, `[add scope]`, or `[add outcome]`. Preserve this guardrail when editing `chains.py` or prompts.
- Do not change the public `Report` JSON shape casually. Mode, warnings, and structure notes intentionally travel in `X-Report-Mode`, `X-Report-Warnings`, and `X-Report-Structure` headers. If the shape changes, update `schemas.py`, `openapi.json` in `ui.py`, `studio.js`, PDF export, and tests together.
- Reports are capability IDs matching `[a-f0-9]{32}`, bounded by `REPORT_TTL` (900s) and `REPORT_LIMIT` (128). Do not add durable resume storage or multi-worker behavior without replacing the in-memory store/rate limiter.

## Fixtures and tests

- `eval/samples/` contains exactly 10 synthetic fixtures; `eval/expected.json` and `tests/test_parser.py` assert that corpus. `data/sample/` contains the demo files (`SAMPLE_resume_guided.docx` and `SAMPLE_resume_01.pdf`) used by `/api/demo/*` and the homepage preview. Do not rename or remove either set; the Docker image copies only `data/sample`.
- Tests and rules-only evaluation require no provider key. Provider behavior is covered with mocks in `tests/test_chains_mock.py`; live Groq quality has not been verified in this repo.
- Rubric weights live in `app/config.py`; rule checks are in `app/services/rubric.py`. Keep the README rubric table consistent with these values.

## Conventions

- Ruff: Python 3.11, line length 100, lint rules `E4,E7,E9,F,I,UP,B`. Run `ruff format` rather than hand-formatting.
- `requirements*.txt` are hash-locked and installed with `--require-hashes`; change `.in` files and regenerate the corresponding `.txt` instead of editing locked versions by hand.
- Keep all fixtures synthetic. Never commit keys or real resumes, and never log resume text, prompts, raw model output, or report IDs.
- `README.md` is the source for setup, API, rubric, and evidence links; `docs/KNOWN_GAPS.md` lists deliberate limitations.
