"""Decides what an upload really is from its content. The extension and declared type only have to agree."""

import re
import zipfile
from pathlib import Path

from app.core.errors import ValidationFailedError

MIME_TYPES = {
    "pdf": "application/pdf",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "txt": "text/plain",
    "csv": "text/csv",
    "png": "image/png",
    "jpg": "image/jpeg",
}
# What browsers and systems without a proper file association send instead.
_UNKNOWN = {"", "application/octet-stream", "binary/octet-stream"}
_ALIASES = {
    "pdf": {"application/x-pdf"},
    "docx": {"application/zip", "application/x-zip-compressed"},
    "pptx": {"application/zip", "application/x-zip-compressed"},
    "xlsx": {"application/zip", "application/x-zip-compressed"},
    "csv": {"text/plain", "application/csv", "application/vnd.ms-excel"},
    "jpg": {"image/jpg", "image/pjpeg"},
}
_OFFICE_MAIN_PART = {"docx": "word/document.xml", "pptx": "ppt/presentation.xml", "xlsx": "xl/workbook.xml"}
# Office files are zip archives. A small upload must not be able to expand without limit.
MAX_UNZIPPED_BYTES = 600 * 1024 * 1024
MAX_ENTRIES = 10_000
# XML text compresses to about a fiftieth. Far beyond that is padding meant to exhaust memory.
MAX_RATIO = 200
RATIO_APPLIES_ABOVE = 10 * 1024 * 1024
SUPPORTED = "PDF, DOCX, PPTX, XLSX, CSV, TXT, PNG, JPG and JPEG"


def detect_file_type(path: Path, filename: str, declared: str | None = None) -> str:
    extension = Path(filename).suffix.lower().lstrip(".")
    extension = "jpg" if extension == "jpeg" else extension
    if extension not in MIME_TYPES:
        raise ValidationFailedError(f"This file type is not supported. Upload {SUPPORTED} files.")

    declared = (declared or "").partition(";")[0].strip().lower()
    if declared not in _UNKNOWN | {MIME_TYPES[extension]} | _ALIASES.get(extension, set()):
        raise ValidationFailedError(
            f"This file was sent as “{declared[:80]}”, which does not match its {extension.upper()} name. "
            "It may have been renamed."
        )

    with path.open("rb") as handle:
        head = handle.read(8192)
    if not head:
        raise ValidationFailedError("This file is empty.")

    matches = {
        "pdf": b"%PDF-" in head[:1024],
        "png": head.startswith(b"\x89PNG\r\n\x1a\n"),
        "jpg": head.startswith(b"\xff\xd8\xff"),
        "txt": _is_text(head),
        "csv": _is_text(head),
    }
    valid = matches[extension] if extension in matches else _is_office_file(path, extension)
    if not valid:
        raise ValidationFailedError(
            f"This file's content is not a valid {extension.upper()} file. "
            "It may be damaged, password-protected or renamed."
        )
    return extension


def _is_text(head: bytes) -> bool:
    if head.startswith((b"\xff\xfe", b"\xfe\xff")):
        return True
    return b"\x00" not in head and not head.startswith((b"%PDF-", b"PK\x03\x04", b"MZ", b"\x7fELF"))


def _is_office_file(path: Path, extension: str) -> bool:
    try:
        with zipfile.ZipFile(path) as archive:
            entries = archive.infolist()
    except (zipfile.BadZipFile, ValueError, NotImplementedError):
        return False
    _check_archive(entries)
    return _OFFICE_MAIN_PART[extension] in {entry.filename for entry in entries}


def _check_archive(entries: list[zipfile.ZipInfo]) -> None:
    """Checked from the archive's index, before anything in it is unpacked.

    Nothing here is ever written to disk by name, so a path that climbs out of the archive could do no harm.
    It is refused anyway, because no office program writes one.
    """
    if len(entries) > MAX_ENTRIES or sum(entry.file_size for entry in entries) > MAX_UNZIPPED_BYTES:
        raise ValidationFailedError("This file expands to an unsafe size and was not accepted.")
    for entry in entries:
        # ZipInfo cuts a name at a NUL and normalises separators, so the raw name is checked.
        name = entry.orig_filename
        if re.match(r"[\\/]|[A-Za-z]:", name) or "\0" in name or ".." in re.split(r"[\\/]", name):
            raise ValidationFailedError("This file contains unsafe paths and was not accepted.")
        if entry.flag_bits & 0x1:
            raise ValidationFailedError(
                "This file is password-protected. Remove the password and upload it again."
            )
        if entry.file_size > RATIO_APPLIES_ABOVE and entry.file_size > MAX_RATIO * max(
            entry.compress_size, 1
        ):
            raise ValidationFailedError("This file expands to an unsafe size and was not accepted.")
        if name.lower().endswith("vbaproject.bin"):
            raise ValidationFailedError(
                "This file contains macros. Save it without macros, then upload that copy."
            )
