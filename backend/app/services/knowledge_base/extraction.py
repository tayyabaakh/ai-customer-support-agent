import re
import unicodedata
import zipfile
from dataclasses import dataclass
from typing import BinaryIO

from docx import Document
from docx.oxml.exceptions import InvalidXmlError
from docx.oxml.table import CT_Tbl
from docx.oxml.text.paragraph import CT_P
from docx.opc.exceptions import PackageNotFoundError
from docx.table import Table
from docx.text.paragraph import Paragraph
from lxml.etree import XMLSyntaxError
from pypdf import PdfReader
from pypdf.errors import FileNotDecryptedError, PdfReadError

from app.services.knowledge_base.uploads import PreparedUpload

MAX_DOCX_UNCOMPRESSED_BYTES = 50 * 1024 * 1024


class DocumentExtractionError(ValueError):
    """Raised when a supported file cannot provide meaningful text."""


@dataclass(frozen=True)
class SourceSegment:
    text: str
    page_number: int | None
    source_type: str
    block_index: int | None = None


def normalize_text(text: str) -> str:
    normalized = unicodedata.normalize("NFKC", text).replace("\r\n", "\n")
    normalized = normalized.replace("\r", "\n")
    lines = [
        re.sub(r"[^\S\n]+", " ", line).strip()
        for line in normalized.split("\n")
    ]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


def extract_document(upload: PreparedUpload) -> list[SourceSegment]:
    upload.stream.seek(0)
    if upload.file_type == "pdf":
        segments = _extract_pdf(upload.stream)
    elif upload.file_type == "docx":
        segments = _extract_docx(upload.stream)
    elif upload.file_type == "txt":
        segments = _extract_txt(upload.stream, upload.file_size)
    else:
        raise DocumentExtractionError("The document format is not supported.")

    meaningful_segments = [
        SourceSegment(
            text=normalized,
            page_number=segment.page_number,
            source_type=segment.source_type,
            block_index=segment.block_index,
        )
        for segment in segments
        if (normalized := normalize_text(segment.text))
        and re.search(r"\w", normalized, flags=re.UNICODE)
    ]
    if not meaningful_segments:
        raise DocumentExtractionError(
            "The document contains no extractable text."
        )
    return meaningful_segments


def _extract_pdf(stream: BinaryIO) -> list[SourceSegment]:
    try:
        reader = PdfReader(stream, strict=False)
        if reader.is_encrypted and not reader.decrypt(""):
            raise DocumentExtractionError("The PDF is encrypted.")
        segments = []
        for page_index, page in enumerate(reader.pages):
            page_text = page.extract_text() or ""
            if page_text.strip():
                segments.append(
                    SourceSegment(
                        text=page_text,
                        page_number=page_index + 1,
                        source_type="pdf_page",
                    )
                )
        return segments
    except DocumentExtractionError:
        raise
    except (
        FileNotDecryptedError,
        PdfReadError,
        OSError,
        ValueError,
        TypeError,
        IndexError,
        KeyError,
    ):
        raise DocumentExtractionError(
            "The PDF is malformed or could not be decrypted."
        ) from None


def _extract_docx(stream: BinaryIO) -> list[SourceSegment]:
    try:
        with zipfile.ZipFile(stream) as archive:
            entries = archive.infolist()
            if (
                "word/document.xml" not in archive.namelist()
                or sum(entry.file_size for entry in entries)
                > MAX_DOCX_UNCOMPRESSED_BYTES
            ):
                raise DocumentExtractionError(
                    "The DOCX file is malformed or exceeds the extraction limit."
                )
        stream.seek(0)
        document = Document(stream)
    except DocumentExtractionError:
        raise
    except (
        zipfile.BadZipFile,
        PackageNotFoundError,
        InvalidXmlError,
        XMLSyntaxError,
        OSError,
        ValueError,
        KeyError,
        EOFError,
        RuntimeError,
    ):
        raise DocumentExtractionError("The DOCX file is malformed.") from None

    segments: list[SourceSegment] = []
    block_index = 0
    for block in document.element.body.iterchildren():
        if isinstance(block, CT_P):
            paragraph = Paragraph(block, document)
            if paragraph.text.strip():
                segments.append(
                    SourceSegment(
                        text=paragraph.text,
                        page_number=None,
                        source_type="docx_paragraph",
                        block_index=block_index,
                    )
                )
            block_index += 1
        elif isinstance(block, CT_Tbl):
            table = Table(block, document)
            for row in table.rows:
                cells = [cell.text.strip() for cell in row.cells]
                row_text = " | ".join(cell for cell in cells if cell)
                if row_text:
                    segments.append(
                        SourceSegment(
                            text=row_text,
                            page_number=None,
                            source_type="docx_table",
                            block_index=block_index,
                        )
                    )
                block_index += 1
    return segments


def _extract_txt(stream: BinaryIO, file_size: int) -> list[SourceSegment]:
    stream.seek(0)
    content = stream.read(file_size)
    if b"\x00" in content:
        raise DocumentExtractionError("The TXT file contains binary content.")
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise DocumentExtractionError(
            "The TXT file must use UTF-8 encoding."
        ) from None

    control_characters = sum(
        1
        for character in text
        if unicodedata.category(character) == "Cc"
        and not character.isspace()
    )
    if text and control_characters / len(text) > 0.02:
        raise DocumentExtractionError("The TXT file contains binary content.")
    return [
        SourceSegment(
            text=paragraph,
            page_number=None,
            source_type="txt",
            block_index=index,
        )
        for index, paragraph in enumerate(text.splitlines())
        if paragraph.strip()
    ]
