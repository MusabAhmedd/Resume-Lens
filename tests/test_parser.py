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
    assert "SAMPLE Candidate" in parsed.text
    assert parsed.pages == (1 if path.suffix == ".pdf" else None)


def test_no_missing_fixtures() -> None:
    assert len(SAMPLES) == 10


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
