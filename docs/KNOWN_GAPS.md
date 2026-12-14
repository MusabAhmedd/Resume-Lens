# Known gaps and boundaries

| Item | State |
|---|---|
| Live Groq evaluation and live score variance | **RUN 2026-11-21** with a supplied key: 30/30 in-range, 75/75 strong-over-weak pairs, 0 variance flags, 3 partial fallbacks; per-stage latency 0.2-2.8s. See `docs/eval/M5-live-local.txt`. |
| Hosted GitHub Actions and public Render deployment | **NOT RUN.** No remote repository was published or public service deployed. A locally tested container and workflow/Blueprint manifests are supplied. |
| Optional saved history/version comparison | **NOT_IMPLEMENTED by design.** Reports are temporary, current reports can be deleted, and history was optional in the brief. |
| OCR, layouts and PDF text | English-only opt-in OCR for image-only pages in either mixed or scanned PDFs. Pages with only a small amount of searchable text are not OCR’d. The column heuristic handles well-separated two-column layouts, not arbitrary layouts or tables; DOCX pagination is not inferred. PDF export's standard font has limited non-Latin glyph coverage. |
| ATS and semantic matching | Advisory heuristics rather than a commercial ATS or hiring score. Exact keyword match can miss synonyms or context. Synthetic labels are not real-world validation. |
| Scale and privacy | Single-worker, bounded in-memory storage and throttling. Report IDs act as capabilities; infrastructure request logs must not retain them. Before opening to high-volume public uploads, isolate document parsing and use a shared short-lived store and limiter. |

Prompt injection is mitigated with role separation, escaped delimited data, typed outputs, and evidence filters, not eliminated. The model has no external tools. A domain-focused multilingual fixture set, stronger layout analysis, and anonymized human evaluation are future work, not claims about the current project.
