import hashlib
import re
import tempfile
import unicodedata
from dataclasses import dataclass
from typing import BinaryIO

from fastapi import UploadFile


UPLOAD_CHUNK_BYTES = 64 * 1024
MAX_FILENAME_LENGTH = 255


class UploadValidationError(ValueError):
    """Base exception for invalid knowledge document uploads."""


class UnsupportedDocumentTypeError(UploadValidationError):
    """Raised when an upload uses an unsupported extension."""


class UploadTooLargeError(UploadValidationError):
    """Raised when an upload exceeds the configured size limit."""


class InvalidDocumentFileError(UploadValidationError):
    """Raised when an upload is empty or its content does not match its type."""


@dataclass
class PreparedUpload:
    filename: str
    file_type: str
    file_size: int
    content_hash: str
    stream: BinaryIO

    def close(self) -> None:
        self.stream.close()


def sanitize_filename(filename: str | None) -> str:
    if not filename:
        raise InvalidDocumentFileError("A filename is required.")

    normalized = unicodedata.normalize("NFKC", filename)
    basename = normalized.replace("\\", "/").rsplit("/", maxsplit=1)[-1]
    basename = re.sub(r"[\x00-\x1f\x7f]", "", basename).strip(" .")
    if not basename:
        raise InvalidDocumentFileError("The filename is invalid.")

    suffix = basename.rsplit(".", maxsplit=1)
    if len(suffix) != 2 or not suffix[0]:
        raise UnsupportedDocumentTypeError(
            "Only PDF, DOCX, and TXT documents are supported."
        )
    extension = suffix[1].lower()
    if extension not in {"pdf", "docx", "txt"}:
        raise UnsupportedDocumentTypeError(
            "Only PDF, DOCX, and TXT documents are supported."
        )

    stem = suffix[0].strip()
    max_stem_length = MAX_FILENAME_LENGTH - len(extension) - 1
    stem = stem[:max_stem_length].rstrip(" .") or "document"
    return f"{stem}.{extension}"


async def prepare_upload(
    upload: UploadFile,
    *,
    max_upload_size_bytes: int,
) -> PreparedUpload:
    if max_upload_size_bytes <= 0:
        raise ValueError("max_upload_size_bytes must be greater than zero.")

    filename = sanitize_filename(upload.filename)
    file_type = filename.rsplit(".", maxsplit=1)[1]
    stream = tempfile.SpooledTemporaryFile(max_size=1024 * 1024, mode="w+b")
    digest = hashlib.sha256()
    file_size = 0

    try:
        while True:
            block = await upload.read(UPLOAD_CHUNK_BYTES)
            if not block:
                break
            file_size += len(block)
            if file_size > max_upload_size_bytes:
                raise UploadTooLargeError(
                    "The document exceeds the maximum upload size."
                )
            stream.write(block)
            digest.update(block)

        if file_size == 0:
            raise InvalidDocumentFileError("The uploaded document is empty.")

        stream.seek(0)
        signature = stream.read(1024)
        stream.seek(0)
        if file_type == "pdf" and b"%PDF-" not in signature:
            raise InvalidDocumentFileError(
                "The uploaded file does not contain a valid PDF signature."
            )
        if file_type == "docx" and not signature.startswith(b"PK\x03\x04"):
            raise InvalidDocumentFileError(
                "The uploaded file does not contain a valid DOCX signature."
            )

        return PreparedUpload(
            filename=filename,
            file_type=file_type,
            file_size=file_size,
            content_hash=digest.hexdigest(),
            stream=stream,
        )
    except BaseException:
        stream.close()
        raise
