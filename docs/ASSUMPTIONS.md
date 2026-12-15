# Assumptions

- The user's explicit provider exception supersedes paid OpenAI API use. GroqCloud and Gemini are supported providers; `OPENAI_CHAT_MODEL` is retained as a legacy setting name. The server enables live AI when either provider key is configured.
- The user waived hard-gate ordering for missing secrets or infrastructure only. Mocked and rules-only runs are not replacements for live evidence. The app uses Flask, Jinja2 and small browser JS; the JavaScript browser tooling and packaged Swagger UI are not UI runtime frameworks for ResumeLens.
- “5 MB” means 5 MiB for the file, with a small extra allowance for the multipart envelope. English OCR is opt-in and processes up to four scanned pages from a PDF. Searchable pages are never submitted to the OCR engine. pdfplumber is the selected PDF parser. DOCX pagination is unknown without rendering.
- An AI-enabled server requires an explicit `ai_consent` choice. Local rules still run when that choice is `0`; the guided SAMPLE is always local.
- Standard sections use English aliases and limited model-proposed headings that must exist on a short source line. Missing fields stay missing. Rewrites are deliberately conservative; a verbatim line plus a placeholder is better than an invented achievement.
- The public `Report` shape stays as specified. Mode, partial-result warnings, and structure notes use response headers. A report is addressed by a private, unguessable capability ID. There is no login or durable history. The Compose/Render design assumes a single worker and instance.
- Scores describe the document and extracted evidence, not the candidate. The evaluation labels refer only to our synthetic fixtures. No Internee.pk-specific policies or real data were supplied.
