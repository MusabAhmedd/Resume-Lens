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
from pdfplumber.utils import cluster_objects
from pdfplumber.utils.exceptions import MalformedPDFException
from werkzeug.datastructures import FileStorage

from app.services.sections import HEADINGS

PDF = "application/pdf"
DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
ZIP = "application/zip"
MAX_PAGES = 12
MAX_TEXT = 36_000
MAX_OCR_PAGES = 4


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
    skipped_scan_pages: tuple[int, ...] = ()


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
        with page.to_image(resolution=120).original as image:
            return pytesseract.image_to_string(image, lang="eng", timeout=4, config="--psm 6")
    except (OSError, RuntimeError, ValueError, MalformedPDFException):
        raise UploadError(
            "ocr_failed", "Local OCR failed or timed out. Upload a searchable export."
        ) from None


def _column_text(page: Page, fallback: str) -> str:
    """Split only pages with repeated wide gutters and recognized headings on both sides."""
    if len(fallback.splitlines()) < 4:
        return fallback
    words = page.extract_words()
    if not 8 <= len(words) <= 2000:
        return fallback
    rows = [sorted(row, key=lambda word: word["x0"]) for row in cluster_objects(words, "top", 3)]
    x0, _, x1, _ = page.bbox
    for percent in (50, 46, 54, 42, 58, 38, 62, 34, 66, 30, 70):
        split = x0 + (x1 - x0) * percent / 100
        prefix: list[str] = []
        left: list[str] = []
        right: list[str] = []
        left_heading = right_heading = False
        pairs = 0
        valid = True
        for row in rows:
            a = [word for word in row if word["x0"] < split]
            b = [word for word in row if word["x0"] >= split]
            pair = bool(a and b and b[0]["x0"] - a[-1]["x1"] >= 26)
            ltext = " ".join(word["text"] for word in a)
            rtext = " ".join(word["text"] for word in b)
            lhead = ltext.casefold().rstrip(":") in HEADINGS
            rhead = rtext.casefold().rstrip(":") in HEADINGS
            crossing = any(word["x0"] < split < word["x1"] for word in a) or bool(
                a and b and not pair
            )
            if not (left or right) and (crossing or not (lhead or rhead)):
                prefix.append(" ".join(word["text"] for word in row))
                continue
            if crossing:
                valid = False
                break
            if a:
                left.append(ltext)
            if b:
                right.append(rtext)
            left_heading |= lhead
            right_heading |= rhead
            pairs += pair
        if valid and pairs >= 2 and left_heading and right_heading:
            return "\n".join(prefix + left + right)
    return fallback


def _pdf(stream: BinaryIO, *, allow_ocr: bool) -> ParsedDocument:
    chunks: list[str] = []
    skipped: list[int] = []
    first_failure: UploadError | None = None
    ocr_attempts = 0
    ocr_used = False
    available = allow_ocr and ocr_available()
    with pdfplumber.open(stream) as document:
        pages = len(document.pages)
        if pages > MAX_PAGES:
            raise UploadError("page_limit", "PDFs may have at most 12 pages.")
        for number, page in enumerate(document.pages, 1):
            try:
                text = clean_text(page.extract_text() or "")
                if any(c.isalnum() for c in text):
                    chunks.append(_column_text(page, text))
                elif page.images:
                    if available and ocr_attempts < MAX_OCR_PAGES:
                        ocr_attempts += 1
                        try:
                            text = clean_text(_ocr_page(page))
                            if not any(c.isalnum() for c in text):
                                raise UploadError(
                                    "ocr_empty", "OCR found no readable text. Try a clearer scan."
                                )
                        except UploadError as exc:
                            first_failure = first_failure or exc
                        else:
                            chunks.append(text)
                            ocr_used = True
                            continue
                    skipped.append(number)
            finally:
                page.close()
    text = clean_text("\n".join(chunks))
    if not text and skipped:
        if first_failure is not None:
            raise first_failure
        message = (
            "This PDF appears scanned. Enable local OCR and retry."
            if ocr_available()
            else "This PDF appears scanned. Run OCR, then upload a searchable PDF."
        )
        raise UploadError("scanned_pdf", message)
    return ParsedDocument(text, "pdf", pages, False, ocr_used, tuple(skipped))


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
            paragraph = item.text.strip()
            style = item.style.name if item.style else ""
            properties = item._p.pPr  # python-docx exposes no public numbering accessor.
            listed = (style or "").startswith(("List Bullet", "List Number")) or (
                properties is not None and properties.numPr is not None
            )
            if paragraph and listed and not paragraph.startswith(("- ", "• ")):
                paragraph = "- " + paragraph
            lines.append(paragraph)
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
        try:
            detected = magic.from_buffer(header, mime=True)
        except Exception:
            raise UploadError("file_type", "The file type could not be verified.") from None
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
