"""Create diverse eval sample fixtures to prevent overfitting to one resume."""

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


# Non-tech marketing resume (PDF) - should score moderately
make_pdf(
    "SAMPLE_resume_15.pdf",
    [
        "Sarah Marketing",
        "sarah.marketing@email.invalid | +1 202 555 0199 | linkedin.com/in/sarahmarketing",
        "",
        "PROFESSIONAL SUMMARY",
        "Marketing specialist with 5+ years of experience in digital campaigns,",
        "content strategy, and brand management. Proven track record of",
        "increasing engagement by 40% and managing budgets up to $50K.",
        "",
        "EXPERIENCE",
        "Marketing Manager | Fictional Agency | 2020 - 2025",
        "- Led digital marketing campaigns reaching 100K+ monthly users",
        "- Managed $50K annual marketing budget across social media channels",
        "- Increased email open rates by 25% through A/B testing",
        "- Coordinated with design and engineering teams on 15+ product launches",
        "",
        "Marketing Coordinator | Startup Co | 2018 - 2020",
        "- Managed social media accounts with 50K followers",
        "- Wrote and published 200+ blog posts and newsletters",
        "- Organized 10+ virtual events with 500+ attendees",
        "",
        "EDUCATION",
        "BA Marketing, State University, 2018",
        "",
        "SKILLS",
        "Digital Marketing, Content Strategy, SEO, SEM, Google Analytics,",
        "Social Media Management, Email Marketing, Campaign Management,",
        "Brand Management, Market Research, Copywriting",
    ],
)

# Resume with NO projects section (DOCX) - should score lower on projects
make_docx(
    "SAMPLE_resume_16.docx",
    [
        "David Developer",
        "david.dev@email.invalid | +1 202 555 0188 | github.com/daviddev",
        "",
        "PROFESSIONAL SUMMARY",
        "Software engineer with 4 years of experience building backend",
        "services and APIs. Strong focus on performance and scalability.",
        "",
        "EXPERIENCE",
        "Senior Software Engineer | Tech Corp | 2022 - 2025",
        "- Designed REST APIs serving 1M+ requests per day",
        "- Reduced API latency by 40% through caching and optimization",
        "- Mentored 3 junior developers and conducted code reviews",
        "",
        "Software Engineer | Web Startup | 2019 - 2022",
        "- Built authentication service using Python and Django",
        "- Integrated Stripe payment processing for e-commerce platform",
        "- Wrote unit tests achieving 90% code coverage",
        "",
        "EDUCATION",
        "BS Computer Science, Tech University, 2019",
        "",
        "SKILLS",
        "Python, Django, PostgreSQL, Redis, Docker, AWS, Git, SQL, APIs",
    ],
)

# Career changer resume (non-tech to tech) (PDF)
make_pdf(
    "SAMPLE_resume_17.pdf",
    [
        "Maria Career",
        "maria.career@email.invalid | +1 202 555 0177",
        "",
        "PROFESSIONAL SUMMARY",
        "Former teacher transitioning to software development. Completed",
        "full-stack web development bootcamp. Strong communication,",
        "problem-solving, and project management skills from 6 years",
        "of classroom experience.",
        "",
        "EXPERIENCE",
        "Lead Teacher | Elementary School | 2017 - 2023",
        "- Managed classroom of 30+ students and improved test scores by 15%",
        "- Developed curriculum for 5 subjects aligned with state standards",
        "- Coordinated with parents and administrators on student progress",
        "",
        "Junior Web Developer | Bootcamp Project | 2024",
        "- Built portfolio website using HTML, CSS, JavaScript, and React",
        "- Created personal finance tracker with local storage",
        "",
        "EDUCATION",
        "Full-Stack Web Development Bootcamp, Code School, 2024",
        "BA Education, State College, 2016",
        "",
        "SKILLS",
        "HTML, CSS, JavaScript, React, Python, Git, GitHub,",
        "Project Management, Communication, Curriculum Development",
    ],
)

# Minimal weak resume (DOCX)
make_docx(
    "SAMPLE_resume_18.docx",
    [
        "John Minimal",
        "",
        "EXPERIENCE",
        "Job",
        "- Did work",
        "",
        "EDUCATION",
        "School",
    ],
)

print("Diverse eval samples created.")
