# Review corrections

| Review finding | Change and evidence |
|---|---|
| UI-only AI consent | The API rejects a missing choice when Groq is configured, rejects invalid/duplicate values, and invokes the reviewer only for `ai_consent=1`. `0` uses local rules. The browser starts unchecked. `tests/test_api.py` and `tests/test_chains_mock.py` cover the behavior. |
| Unverified Groq connection | SDK-shaped 429/timeout and malformed-response tests are local mocks, not evidence of a live call. Short Retry-After values are respected; a longer provider cooldown ends outstanding stages rather than sending more requests. `docs/eval/revision-live.txt` documents the missing-key preflight. |
| Mixed searchable/scanned PDFs | Opt-in OCR runs only on image-only pages, up to four attempts per file. Searchable pages stay in order; unsuccessful/untreated scanned pages are listed in report warnings. Parser tests include real mixed-page Tesseract OCR and mocked failure/limit cases. |
| Resume layouts and section boundaries | Added English aliases, a conservative two-column PDF heuristic, wrapped bullet handling, native DOCX lists, employer-first and multi-line roles, and multi-line education records. `tests/test_sections.py` generates synthetic layouts; this is not arbitrary layout recovery. |
| Report storage | Kept single-worker, in-memory reports for the privacy-first internship deployment. Added concurrent upload/slot release and bounded store eviction tests. A shared TTL store is still a prerequisite for multiple workers or instances. |
| Submission contents | The revised ZIP is built with `git archive` from tracked source and excludes repository metadata, nested archives, credentials, dependency folders, and workspace artifacts. |

`docs/eval/revision.txt` records the locked install, lint and format checks, 59 Python tests, deterministic evaluation and Chromium walkthrough. `docs/eval/revision-compose.txt` records a repeat from a clean local clone using Docker Compose. Hosted GitHub Actions and public Render were not rerun.

To perform the remaining live verification, privately export `GROQ_API_KEY` and run `python -m eval.run_eval --mode live --runs 3` in the pinned environment. That command sends only the bundled synthetic documents and synthetic job description. Do not include a real key in any submission or share it in review output.
