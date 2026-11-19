# Jury walkthrough · three minutes

**Before starting:** Open the running app. If using Docker, wait for the health check. Leave `GROQ_API_KEY` unset to reproduce the offline walkthrough. The guided demo does not send any data to Groq even when a key is configured. Keep the [evidence](eval/) and [sample PDF](sample-reports/SAMPLE_developing_report.pdf) open as backups.

| Time | On screen | What to say |
|---|---|---|
| 0:00–0:30 | [Studio](screenshots/01-studio.png) | “This tool helps someone decide what to change in their resume. It accepts PDF and DOCX; a JD is optional.” Open **Data handling and deletion** to show retention. |
| 0:30–1:20 | Click **Run sample review** | “This is a fictional SAMPLE and the rules-only flow. The score breaks down content, structure, skills, impact, and ATS readability. JD overlap is separate from that score.” |
| 1:20–2:00 | Open the rewrite and ATS details | Show the selected original and improved line. Explain that `[add metric]` is a request for a verifiable detail, not a generated claim. Point to the missing terms in the synthetic JD. |
| 2:00–2:35 | Export PDF, open it, then delete the report | Show the SAMPLE notice in the PDF. Explain that deleting removes the server report, not already downloaded copies. |
| 2:35–3:00 | `/docs` and `docs/eval/M8.txt` | Show the API endpoints and read the rules-only consistency evidence. Say explicitly that the real provider was not run in this workspace. |

If time allows, click **Try the stronger SAMPLE instead** for a contrasting score, or drag `data/sample/SAMPLE_resume_01.pdf` into the upload area and paste `Python and Docker are required.`
