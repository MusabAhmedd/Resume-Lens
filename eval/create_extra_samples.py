"""Generate additional eval sample fixtures for F12."""

from io import BytesIO
from pathlib import Path

from docx import Document
from reportlab.pdfgen import canvas

ROOT = Path(__file__).resolve().parent / "samples"


def make_pdf(name, lines, x=50, y=750, font_size=10):
    stream = BytesIO()
    c = canvas.Canvas(stream)
    c.setFont("Helvetica", font_size)
    for line in lines:
        c.drawString(x, y, line)
        y -= 14
        if y < 50:
            c.showPage()
            c.setFont("Helvetica", font_size)
            y = 750
    c.save()
    (ROOT / name).write_bytes(stream.getvalue())


def make_docx(name, paragraphs):
    stream = BytesIO()
    doc = Document()
    for p in paragraphs:
        doc.add_paragraph(p)
    doc.save(stream)
    (ROOT / name).write_bytes(stream.getvalue())


# Student/fresher resume (PDF)
make_pdf(
    "SAMPLE_resume_11.pdf",
    [
        "Jane Student",
        "jane.student@email.invalid | +1 202 555 0199 | linkedin.com/in/janestudent",
        "",
        "EDUCATION",
        "State University, BS Computer Science, Expected 2026, GPA: 3.8",
        "",
        "PROJECTS",
        "Personal Portfolio Website",
        "- Built a responsive portfolio using HTML, CSS, and JavaScript",
        "- Deployed on GitHub Pages with custom domain",
        "",
        "Campus Event Management System",
        "- Developed a web app for managing university events using Python and Flask",
        "- Integrated PostgreSQL database and user authentication",
        "",
        "SKILLS",
        "Python, JavaScript, HTML, CSS, Flask, PostgreSQL, Git",
        "",
        "CERTIFICATIONS",
        "Google IT Support Professional Certificate, 2025",
    ],
)

# Career changer resume (DOCX)
make_docx(
    "SAMPLE_resume_12.docx",
    [
        "Michael Career",
        "m.career@email.invalid | +1 202 555 0188",
        "",
        "PROFESSIONAL SUMMARY",
        "Marketing professional transitioning to data analysis. 5 years of experience in campaign management,",
        "customer insights, and cross-functional collaboration. Completed data analytics bootcamp.",
        "",
        "EXPERIENCE",
        "Marketing Manager | Fictional Agency | 2020 - 2025",
        "- Managed marketing campaigns with budgets up to $100K",
        "- Analyzed customer data to improve targeting by 25%",
        "- Collaborated with engineering teams on product launches",
        "",
        "Data Analyst Intern | Fictional Startup | 2024 - 2024",
        "- Built dashboards using Tableau and Python",
        "- Cleaned and analyzed datasets with 100K+ records",
        "",
        "EDUCATION",
        "Data Analytics Bootcamp, Fictional Institute, 2024",
        "BA Marketing, State College, 2018",
        "",
        "SKILLS",
        "Python, SQL, Tableau, Excel, Marketing Analytics, Campaign Management",
    ],
)

# Two-column resume (PDF) - using absolute positioning
make_pdf(
    "SAMPLE_resume_13.pdf",
    [
        "Alex TwoColumn",
        "alex@email.invalid | +1 202 555 0177",
        "",
        "Left Column",
        "Experience",
        "Software Engineer | Fictional Tech | 2021 - 2025",
        "- Built REST APIs using Python and Django",
        "- Improved system performance by 40%",
        "",
        "Right Column",
        "Skills",
        "Python, Django, PostgreSQL, AWS, Docker",
        "",
        "Education",
        "BS Computer Science, Tech University, 2021",
    ],
    x=50,
    y=750,
)

# Weak resume (DOCX)
make_docx(
    "SAMPLE_resume_14.docx",
    [
        "Weak Candidate",
        "",
        "EXPERIENCE",
        "Various jobs",
        "- Did stuff",
        "- Worked on things",
        "",
        "EDUCATION",
        "School",
        "",
        "SKILLS",
        "Everything",
    ],
)

print("Additional eval samples created.")
