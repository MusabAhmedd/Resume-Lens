from dataclasses import dataclass
from pathlib import PurePath
from shutil import which
from tempfile import TemporaryFile
from typing import BinaryIO, Literal
from unicodedata import category, normalize
from zipfile import ZipFile

import magic
import pdfplumber
import pytesseract
from docx import Document
from docx.text.paragraph import Paragraph
from pdfplumber.page import Page
from werkzeug.datastructures import FileStorage

PDF = "application/pdf"
DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
ZIP = "application/zip"
MAX_PAGES = 12
MAX_TEXT = 36_000


class UploadError(ValueError):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class ParsedDocument:
    text: str
    kind: Literal["pdf", "docx"]
    pages: int | None
    has_tables: bool
    ocr_used: bool = False


def clean_text(text: str) -> str:
    text = normalize("NFC", text.replace("\r\n", "\n").replace("\r", "\n"))
    safe = "".join(c for c in text if c in "\n\t" or not category(c).startswith("C"))
    return "\n".join(" ".join(line.split()) for line in safe.splitlines()).strip()


def ocr_available() -> bool:
    return which("tesseract") is not None


def _ocr_page(page: Page) -> str:
    x0, y0, x1, y1 = page.mediabox
    if max(abs(x1 - x0), abs(y1 - y0)) > 1400:
        raise UploadError("ocr_limit", "Scanned PDF dimensions are too large for local OCR.")
    try:
        image = page.to_image(resolution=120).original
        return pytesseract.image_to_string(image, lang="eng", timeout=4, config="--psm 6")
    except (RuntimeError, pytesseract.TesseractNotFoundError):
        raise UploadError(
            "ocr_failed", "Local OCR failed or timed out. Upload a searchable export."
        ) from None


def _pdf(stream: BinaryIO, *, allow_ocr: bool) -> ParsedDocument:
    chunks: list[str] = []
    has_images = ocr_used = False
    with pdfplumber.open(stream) as document:
        pages = len(document.pages)
        if pages > MAX_PAGES:
            raise UploadError("page_limit", "PDFs may have at most 12 pages.")
        for page in document.pages:
            chunks.append(page.extract_text() or "")
            has_images |= bool(page.images)
            page.close()
        text = clean_text("\n".join(chunks))
        if not any(c.isalnum() for c in text) and has_images:
            if not allow_ocr or not ocr_available():
                message = (
                    "This PDF appears scanned. Enable local OCR and retry."
                    if ocr_available()
                    else "This PDF appears scanned. Run OCR, then upload a searchable PDF."
                )
                raise UploadError("scanned_pdf", message)
            if pages > 4:
                raise UploadError(
                    "ocr_limit", "Local OCR is limited to scanned PDFs of four pages or fewer."
                )
            text = clean_text("\n".join(_ocr_page(page) for page in document.pages))
            ocr_used = True
            if not any(c.isalnum() for c in text):
                raise UploadError(
                    "ocr_empty", "OCR did not find readable text. Try a clearer scan or a DOCX."
                )
    return ParsedDocument(text, "pdf", pages, False, ocr_used)


def _docx(stream: BinaryIO) -> ParsedDocument:
    with ZipFile(stream) as archive:
        entries = archive.infolist()
        names = {entry.filename for entry in entries}
        if len(entries) > 256 or sum(entry.file_size for entry in entries) > 25 * 1024**2:
            raise UploadError("archive_limit", "The expanded DOCX exceeds safe processing limits.")
        if len(entries) != len(names) or not {"[Content_Types].xml", "word/document.xml"} <= names:
            raise UploadError("invalid_docx", "The file is not a valid DOCX document.")
        if any(
            entry.flag_bits & 1 or entry.filename.lower().endswith("vbaproject.bin")
            for entry in entries
        ):
            raise UploadError(
                "invalid_docx", "Encrypted or macro-enabled documents are not accepted."
            )
    stream.seek(0)
    document = Document(stream)
    lines: list[str] = []
    has_tables = False
    for item in document.iter_inner_content():
        if isinstance(item, Paragraph):
            lines.append(item.text)
        else:
            has_tables = True
            lines.extend(" | ".join(cell.text for cell in row.cells) for row in item.rows)
    # DOCX layout depends on the renderer and fonts. Do not infer a recorded page count.
    return ParsedDocument(clean_text("\n".join(lines)), "docx", None, has_tables)


def parse_upload(file: FileStorage, max_upload: int, *, allow_ocr: bool = False) -> ParsedDocument:
    ext = PurePath(file.filename or "").suffix.lower()
    expected = {".pdf": PDF, ".docx": DOCX}.get(ext)
    if expected is None:
        raise UploadError("file_type", "Choose a PDF or DOCX resume.")
    allowed_declared = {"", "application/octet-stream", expected}
    if file.mimetype not in allowed_declared:
        raise UploadError("file_type", "The declared file type does not match the extension.")
    with TemporaryFile(mode="w+b") as stream:
        size = 0
        while chunk := file.stream.read(64 * 1024):
            size += len(chunk)
            if size > max_upload:
                raise UploadError("file_size", "The resume exceeds the 5 MB limit.")
            stream.write(chunk)
        stream.seek(0)
        header = stream.read(8192)
        stream.seek(0)
        if not header:
            raise UploadError("empty_file", "The uploaded file is empty.")
        detected = magic.from_buffer(header, mime=True)
        if ext == ".pdf" and (not header.startswith(b"%PDF-") or detected != PDF):
            raise UploadError("file_type", "The file bytes do not match a PDF.")
        if ext == ".docx" and (
            not header.startswith(b"PK\x03\x04")
            or detected not in {ZIP, DOCX, "application/octet-stream"}
        ):
            raise UploadError("file_type", "The file bytes do not match a DOCX.")
        try:
            parsed = _pdf(stream, allow_ocr=allow_ocr) if ext == ".pdf" else _docx(stream)
        except UploadError:
            raise
        except Exception:
            # Third-party document readers can surface many implementation-specific errors.
            raise UploadError(
                "unreadable_file", "The file could not be read. Export it again and retry."
            ) from None
    if not any(c.isalnum() for c in parsed.text):
        raise UploadError("empty_text", "No readable text was found. Export a text-based resume.")
    if len(parsed.text) > MAX_TEXT:
        raise UploadError("text_limit", "The extracted resume text is too long.")
    return parsed
