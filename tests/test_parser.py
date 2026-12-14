from io import BytesIO
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

import pytest
from werkzeug.datastructures import FileStorage

from app.services.parser import DOCX, PDF, UploadError, parse_upload

SAMPLES = sorted((Path(__file__).resolve().parents[1] / "eval/samples").glob("SAMPLE_resume_*"))


@pytest.mark.parametrize("path", SAMPLES, ids=lambda path: path.name)
def test_sample_parse(path: Path) -> None:
    with path.open("rb") as stream:
        parsed = parse_upload(FileStorage(stream, path.name), 5 * 1024**2)
    assert parsed.kind == path.suffix.lstrip(".")
    assert parsed.pages == (1 if path.suffix == ".pdf" else None)
    # Original 10 fixtures contain "SAMPLE Candidate"; newer ones may not.
    if int(path.stem.split("_")[-1]) <= 10:
        assert "SAMPLE Candidate" in parsed.text


def test_no_missing_fixtures() -> None:
    assert len(SAMPLES) == 18


def test_docx_cannot_be_arbitrary_zip() -> None:
    buffer = BytesIO()
    with ZipFile(buffer, "w", compression=ZIP_DEFLATED) as archive:
        archive.writestr("other.txt", "hello")
    buffer.seek(0)
    with pytest.raises(UploadError, match="not a valid DOCX"):
        parse_upload(FileStorage(buffer, "other.docx", content_type=DOCX), 5 * 1024**2)


def test_unreadable_pdf() -> None:
    with pytest.raises(UploadError, match="could not be read"):
        parse_upload(
            FileStorage(BytesIO(b"%PDF-1.7\ncorrupt"), "a.pdf", content_type=PDF), 5 * 1024**2
        )


def test_magic_failure_returns_a_clean_upload_error(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.services import parser

    def fail(_header: bytes, mime: bool = True) -> str:
        raise RuntimeError("Synthetic libmagic failure")

    monkeypatch.setattr(parser.magic, "from_buffer", fail)
    with pytest.raises(UploadError) as exc:
        parse_upload(FileStorage(BytesIO(b"%PDF-1.7\n"), "a.pdf", content_type=PDF), 5 * 1024**2)
    assert exc.value.code == "file_type"


def test_password_protected_pdf_is_rejected_cleanly() -> None:
    from reportlab.lib import pdfencrypt
    from reportlab.pdfgen.canvas import Canvas

    stream = BytesIO()
    canvas = Canvas(stream, encrypt=pdfencrypt.StandardEncryption("secret"))
    canvas.drawString(50, 750, "SAMPLE Encrypted")
    canvas.save()
    stream.seek(0)
    with pytest.raises(UploadError) as exc:
        parse_upload(FileStorage(stream, "SAMPLE_encrypted.pdf"), 5 * 1024**2)
    assert exc.value.code == "unreadable_file"


def test_pdf_page_limit() -> None:
    from reportlab.pdfgen.canvas import Canvas

    stream = BytesIO()
    canvas = Canvas(stream)
    for page in range(13):
        canvas.drawString(50, 750, f"SAMPLE page {page}")
        canvas.showPage()
    canvas.save()
    stream.seek(0)
    with pytest.raises(UploadError) as exc:
        parse_upload(FileStorage(stream, "SAMPLE_long.pdf"), 5 * 1024**2)
    assert exc.value.code == "page_limit"


def test_image_only_pdf_ocr_opt_in() -> None:
    from PIL import Image, ImageDraw, ImageFont
    from reportlab.lib.utils import ImageReader
    from reportlab.pdfgen.canvas import Canvas

    from app.services.parser import ocr_available

    image = Image.new("RGB", (960, 350), "white")
    draw = ImageDraw.Draw(image)
    font = ImageFont.load_default(size=48)
    draw.text(
        (35, 25), "SAMPLE RESUME\nExperience\nWrote tests for project", font=font, fill="black"
    )
    stream = BytesIO()
    pdf = Canvas(stream)
    pdf.drawImage(ImageReader(image), 40, 500, width=480, height=175)
    pdf.showPage()
    pdf.save()
    with pytest.raises(UploadError) as exc:
        parse_upload(FileStorage(BytesIO(stream.getvalue()), "scan.pdf"), 5 * 1024**2)
    assert exc.value.code == "scanned_pdf"
    if ocr_available():
        parsed = parse_upload(
            FileStorage(BytesIO(stream.getvalue()), "scan.pdf"), 5 * 1024**2, allow_ocr=True
        )
        assert parsed.ocr_used and "SAMPLE RESUME" in parsed.text and "Experience" in parsed.text


@pytest.fixture
def mixed_pdf() -> bytes:
    from PIL import Image, ImageDraw, ImageFont
    from reportlab.lib.utils import ImageReader
    from reportlab.pdfgen.canvas import Canvas

    image = Image.new("RGB", (900, 300), "white")
    ImageDraw.Draw(image).text(
        (35, 25), "Skills\nTesseract Python", font=ImageFont.load_default(size=49), fill="black"
    )
    stream = BytesIO()
    pdf = Canvas(stream)
    pdf.drawString(40, 770, "SAMPLE Searchable Heading")
    pdf.showPage()
    pdf.drawImage(ImageReader(image), 40, 500, width=450, height=150)
    pdf.showPage()
    pdf.drawString(40, 770, "SAMPLE Searchable Ending")
    pdf.showPage()
    pdf.save()
    return stream.getvalue()


def test_mixed_pdf_keeps_text_and_warns_about_skipped_scan(mixed_pdf: bytes) -> None:
    from app.services.report import assemble_report

    document = parse_upload(FileStorage(BytesIO(mixed_pdf), "SAMPLE_mixed.pdf"), 5 * 1024**2)
    assert document.pages == 3 and document.skipped_scan_pages == (2,) and not document.ocr_used
    assert document.text.splitlines() == ["SAMPLE Searchable Heading", "SAMPLE Searchable Ending"]
    assert any("pages not read: 2" in warning for warning in assemble_report(document).warnings)


def test_mixed_pdf_ocr_fills_only_the_scanned_page_in_order(mixed_pdf: bytes) -> None:
    from app.services.parser import ocr_available

    if not ocr_available():
        pytest.skip("Tesseract not installed; opt-out path is tested independently")
    document = parse_upload(
        FileStorage(BytesIO(mixed_pdf), "SAMPLE_mixed.pdf"), 5 * 1024**2, allow_ocr=True
    )
    assert document.ocr_used and not document.skipped_scan_pages
    assert document.text.splitlines() == [
        "SAMPLE Searchable Heading",
        "Skills",
        "Tesseract Python",
        "SAMPLE Searchable Ending",
    ]


def test_mixed_pdf_ocr_failure_preserves_other_pages(
    mixed_pdf: bytes, monkeypatch: pytest.MonkeyPatch
) -> None:
    from pdfplumber.page import Page

    from app.services import parser

    def fail(page: Page) -> str:
        assert page.page_number == 2
        raise UploadError("ocr_failed", "Synthetic timeout")

    monkeypatch.setattr(parser, "ocr_available", lambda: True)
    monkeypatch.setattr(parser, "_ocr_page", fail)
    document = parse_upload(
        FileStorage(BytesIO(mixed_pdf), "SAMPLE_mixed.pdf"), 5 * 1024**2, allow_ocr=True
    )
    assert document.skipped_scan_pages == (2,) and "Searchable Ending" in document.text


def test_long_docx_text_is_rejected() -> None:
    from docx import Document

    stream = BytesIO()
    doc = Document()
    doc.add_paragraph("SAMPLE word " * 4000)
    doc.save(stream)
    stream.seek(0)
    with pytest.raises(UploadError) as exc:
        parse_upload(FileStorage(stream, "SAMPLE_long.docx"), 5 * 1024**2)
    assert exc.value.code == "text_limit"


def test_ocr_page_budget_preserves_read_order(monkeypatch: pytest.MonkeyPatch) -> None:
    from pdfplumber.page import Page
    from PIL import Image
    from reportlab.lib.utils import ImageReader
    from reportlab.pdfgen.canvas import Canvas

    from app.services import parser

    stream = BytesIO()
    pdf = Canvas(stream)
    pdf.drawString(42, 740, "SAMPLE Searchable")
    pdf.showPage()
    image = ImageReader(Image.new("RGB", (40, 30), "white"))
    for _ in range(5):
        pdf.drawImage(image, 50, 50, width=440, height=500)
        pdf.showPage()
    pdf.save()
    stream.seek(0)
    calls: list[int] = []

    def ocr(page: Page) -> str:
        calls.append(page.page_number)
        return f"SAMPLE scan {page.page_number}"

    monkeypatch.setattr(parser, "ocr_available", lambda: True)
    monkeypatch.setattr(parser, "_ocr_page", ocr)
    parsed = parse_upload(
        FileStorage(stream, "SAMPLE_mixed_limit.pdf"), 5 * 1024**2, allow_ocr=True
    )
    assert calls == [2, 3, 4, 5]
    assert parsed.skipped_scan_pages == (6,) and "SAMPLE scan 5" in parsed.text
