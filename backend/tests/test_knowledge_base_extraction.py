import asyncio
import hashlib
from io import BytesIO
import zipfile

import pytest
from docx import Document
from fastapi import UploadFile
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from app.services.knowledge_base.extraction import (
    DocumentExtractionError,
    extract_document,
)
from app.services.knowledge_base.uploads import (
    InvalidDocumentFileError,
    UnsupportedDocumentTypeError,
    UploadTooLargeError,
    prepare_upload,
    sanitize_filename,
)


def create_pdf(*, text: str = "PDF policy text", encrypted: bool = False) -> bytes:
    writer = PdfWriter()
    page = writer.add_blank_page(width=300, height=300)
    font = DictionaryObject(
        {
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject("/Helvetica"),
        }
    )
    page[NameObject("/Resources")] = DictionaryObject(
        {
            NameObject("/Font"): DictionaryObject(
                {NameObject("/F1"): font}
            )
        }
    )
    content = DecodedStreamObject()
    content.set_data(
        f"BT /F1 12 Tf 72 220 Td ({text}) Tj ET".encode("ascii")
    )
    page[NameObject("/Contents")] = content
    if encrypted:
        writer.encrypt("password")
    output = BytesIO()
    writer.write(output)
    return output.getvalue()


def create_docx() -> bytes:
    document = Document()
    document.add_paragraph("Before the table.")
    table = document.add_table(rows=1, cols=2)
    table.cell(0, 0).text = "Window"
    table.cell(0, 1).text = "30 days"
    document.add_paragraph("After the table.")
    output = BytesIO()
    document.save(output)
    return output.getvalue()


def create_malformed_docx() -> bytes:
    output = BytesIO()
    with zipfile.ZipFile(output, mode="w") as archive:
        archive.writestr("word/document.xml", b"<invalid")
    return output.getvalue()


def make_upload(filename: str, content: bytes) -> UploadFile:
    return UploadFile(filename=filename, file=BytesIO(content))


def test_filename_sanitization_removes_client_paths_and_rejects_bad_types() -> None:
    assert sanitize_filename(r"..\private\returns.txt") == "returns.txt"
    assert len(sanitize_filename("a" * 300 + ".pdf")) == 255

    with pytest.raises(UnsupportedDocumentTypeError):
        sanitize_filename("customers.csv")


def test_upload_is_streamed_hashed_and_checked_against_size_limit() -> None:
    content = b"\xef\xbb\xbfReturn policy"
    prepared = asyncio.run(
        prepare_upload(
            make_upload("../../policy.txt", content),
            max_upload_size_bytes=100,
        )
    )
    try:
        assert prepared.filename == "policy.txt"
        assert prepared.file_type == "txt"
        assert prepared.file_size == len(content)
        assert prepared.content_hash == hashlib.sha256(content).hexdigest()
        assert prepared.stream.read() == content
    finally:
        prepared.close()

    with pytest.raises(UploadTooLargeError):
        asyncio.run(
            prepare_upload(
                make_upload("policy.txt", b"too large"),
                max_upload_size_bytes=4,
            )
        )


def test_upload_rejects_empty_files_and_mismatched_signatures() -> None:
    with pytest.raises(InvalidDocumentFileError, match="empty"):
        asyncio.run(
            prepare_upload(
                make_upload("empty.txt", b""),
                max_upload_size_bytes=100,
            )
        )
    with pytest.raises(InvalidDocumentFileError, match="PDF signature"):
        asyncio.run(
            prepare_upload(
                make_upload("fake.pdf", b"not a PDF"),
                max_upload_size_bytes=100,
            )
        )


def test_pdf_extraction_preserves_page_number_and_rejects_encrypted_files() -> None:
    prepared = asyncio.run(
        prepare_upload(
            make_upload("policy.pdf", create_pdf()),
            max_upload_size_bytes=10000,
        )
    )
    try:
        segments = extract_document(prepared)
        assert segments[0].text == "PDF policy text"
        assert segments[0].page_number == 1
        assert segments[0].source_type == "pdf_page"
    finally:
        prepared.close()

    encrypted = asyncio.run(
        prepare_upload(
            make_upload("locked.pdf", create_pdf(encrypted=True)),
            max_upload_size_bytes=10000,
        )
    )
    try:
        with pytest.raises(DocumentExtractionError, match="encrypted"):
            extract_document(encrypted)
    finally:
        encrypted.close()

    textless = asyncio.run(
        prepare_upload(
            make_upload("blank.pdf", create_pdf(text="")),
            max_upload_size_bytes=10000,
        )
    )
    try:
        with pytest.raises(DocumentExtractionError, match="no extractable text"):
            extract_document(textless)
    finally:
        textless.close()


def test_docx_extraction_includes_paragraphs_and_table_content() -> None:
    prepared = asyncio.run(
        prepare_upload(
            make_upload("policy.docx", create_docx()),
            max_upload_size_bytes=100000,
        )
    )
    try:
        segments = extract_document(prepared)
    finally:
        prepared.close()

    assert [segment.text for segment in segments] == [
        "Before the table.",
        "Window | 30 days",
        "After the table.",
    ]
    assert {segment.source_type for segment in segments} == {
        "docx_paragraph",
        "docx_table",
    }


def test_malformed_docx_is_rejected_with_a_safe_error() -> None:
    prepared = asyncio.run(
        prepare_upload(
            make_upload("malformed.docx", create_malformed_docx()),
            max_upload_size_bytes=10000,
        )
    )
    try:
        with pytest.raises(DocumentExtractionError, match="malformed"):
            extract_document(prepared)
    finally:
        prepared.close()


def test_txt_extraction_supports_utf8_bom_and_rejects_invalid_or_binary_text() -> None:
    valid = asyncio.run(
        prepare_upload(
            make_upload("policy.txt", b"\xef\xbb\xbfReturn policy\nSecond line."),
            max_upload_size_bytes=1000,
        )
    )
    try:
        segments = extract_document(valid)
    finally:
        valid.close()
    assert [segment.text for segment in segments] == [
        "Return policy",
        "Second line.",
    ]

    invalid = asyncio.run(
        prepare_upload(
            make_upload("invalid.txt", b"\xff\xfe"),
            max_upload_size_bytes=1000,
        )
    )
    try:
        with pytest.raises(DocumentExtractionError, match="UTF-8"):
            extract_document(invalid)
    finally:
        invalid.close()

    binary = asyncio.run(
        prepare_upload(
            make_upload("binary.txt", b"policy\x00data"),
            max_upload_size_bytes=1000,
        )
    )
    try:
        with pytest.raises(DocumentExtractionError, match="binary"):
            extract_document(binary)
    finally:
        binary.close()


def test_malformed_and_textless_documents_are_rejected() -> None:
    malformed = asyncio.run(
        prepare_upload(
            make_upload("malformed.pdf", b"%PDF-1.4 not a valid document"),
            max_upload_size_bytes=1000,
        )
    )
    try:
        with pytest.raises(DocumentExtractionError, match="malformed"):
            extract_document(malformed)
    finally:
        malformed.close()

    textless = asyncio.run(
        prepare_upload(
            make_upload("blank.txt", b" \n\t "),
            max_upload_size_bytes=1000,
        )
    )
    try:
        with pytest.raises(DocumentExtractionError, match="no extractable text"):
            extract_document(textless)
    finally:
        textless.close()
