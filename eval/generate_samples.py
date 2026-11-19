"""Deterministically generate fictional test resumes. No Internee.pk data is used."""

from pathlib import Path
from shutil import copyfile

from docx import Document
from reportlab.pdfgen.canvas import Canvas

ROOT = Path(__file__).resolve().parent / "samples"
ROLES = [
    (
        "Data Intern",
        "Python, SQL, pandas",
        "Analyzed 240 survey responses using Python",
        "Reduced report preparation time by 30%",
    ),
    (
        "Frontend Intern",
        "JavaScript, Git, CSS",
        "Built 8 accessible pages using JavaScript",
        "Reduced layout shift by 20%",
    ),
    (
        "QA Intern",
        "pytest, Git, SQL",
        "Wrote 43 regression tests with pytest",
        "Detected 12 duplicate records with SQL",
    ),
    (
        "Support Intern",
        "Excel, Documentation, Communication",
        "Resolved 72 support requests",
        "Documented 15 common fixes in Excel",
    ),
    (
        "Research Intern",
        "Python, pandas, Statistics",
        "Cleaned 420 records using pandas",
        "Validated 35 survey responses",
    ),
]


def generate() -> None:
    for i in range(1, 11):
        title, skills, first, second = ROLES[(i - 1) % len(ROLES)]
        lines = [f"SAMPLE Candidate {i:02d}"]
        if i <= 5:
            lines.extend(
                [
                    f"sample{i}@example.invalid | +1 202 555 01{i:02d}",
                    "Summary",
                    f"Entry-level {title.lower()} with project experience.",
                    "Experience",
                    f"{title} | Fictional Studio | 2023 - 2024",
                    f"- {first}",
                    f"- {second}",
                    "Education",
                    "BS Computing | Imaginary University | 2025",
                    "Projects",
                    "Classroom Project",
                    f"- {first}",
                    "Skills",
                    skills,
                ]
            )
            if i % 2:
                lines.extend(["Certifications", "Fictional Fundamentals Certificate"])
            if i == 4:
                lines[1] = "sample4@example.invalid"
                lines[5] = f"{title} | Fictional Studio | 2023/02 - 2024"
            if i == 5:
                del lines[10:13]  # Strong work history but no projects section.
        else:
            lines.extend(
                [
                    "About Me",
                    f"Interested in {title.lower()} work.",
                    "Experience",
                    f"Helper | Fictional Studio | {'2024' if i % 2 else '2023/02'}",
                    f"- {('Helped with tasks', 'Was responsible for things', 'Worked on stuff')[i % 3]}",
                ]
            )
            if i % 2:
                lines.extend(["Skills", skills.split(",")[0]])
            if i == 8:
                del lines[-1]  # No bullet evidence at all.
            if i == 10:
                lines[3] = "Professional Experience"
                lines[-1] = "- Reviewed inventory notes"
        stem = ROOT / f"SAMPLE_resume_{i:02d}"
        if i % 2:
            canvas = Canvas(str(stem.with_suffix(".pdf")), invariant=1)
            for index, line in enumerate(lines):
                canvas.drawString(50, 790 - 22 * index, line)
            canvas.showPage()
            canvas.save()
        else:
            document = Document()
            for line in lines:
                document.add_paragraph(line)
            document.save(stem.with_suffix(".docx"))


def generate_demo() -> None:
    demo = ROOT.parents[1] / "data" / "sample"
    demo.mkdir(parents=True, exist_ok=True)
    copyfile(ROOT / "SAMPLE_resume_01.pdf", demo / "SAMPLE_resume_01.pdf")
    resume = Document()
    for line in (
        "SAMPLE Candidate — Riley Example",
        "riley@example.invalid",
        "Summary: Computing student interested in data operations.",
        "Experience",
        "Data Assistant | Fictional Studio | 2024",
        "- I updated reports in Excel",
        "- Reviewed 18 support records for missing fields",
        "Education: BS Computing | Imaginary University | 2025",
        "Projects",
        "Classroom Data Project",
        "- Built a Python script to check CSV exports",
        "Skills: Python, Excel, Git, Communication",
    ):
        resume.add_paragraph(line)
    resume.save(demo / "SAMPLE_resume_guided.docx")


if __name__ == "__main__":
    generate()
    generate_demo()
