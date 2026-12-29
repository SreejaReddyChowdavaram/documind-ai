"""The document pipeline: read, chunk, embed, store.

Safe to run twice. All rows are written in one transaction that first removes earlier results, so a
retry or a duplicate job never leaves a document half indexed.
"""

import logging
import tempfile
import uuid
from pathlib import Path

from celery.exceptions import SoftTimeLimitExceeded
from sqlalchemy import delete, update

from app.core.errors import AppError
from app.db.base import session_scope, utcnow
from app.db.models import Document, DocumentChunk, DocumentNote, DocumentPage, DocumentStatus, ScanStatus
from app.providers.registry import get_embedder
from app.services import scanner
from app.services.ai import EMBED_BATCH, AIGateway
from app.services.chunking import Chunk, chunk_units
from app.services.files import remove_files
from app.services.isolation import extract_isolated
from app.services.jobs import JobCancelled
from app.services.storage import get_storage

logger = logging.getLogger(__name__)
INFECTED = "This file was blocked and deleted because a virus was found in it."


# A run may only touch a document that is still waiting for it.
UNFINISHED = (DocumentStatus.UPLOADED, DocumentStatus.QUEUED, DocumentStatus.PROCESSING)


class InfectedError(AppError):
    code = "infected"


def set_progress(document_id: uuid.UUID, stage: str, progress: int) -> None:
    with session_scope() as session:
        changed = session.execute(
            update(Document)
            .where(Document.id == document_id, Document.status == DocumentStatus.PROCESSING)
            .values(stage=stage, progress=progress)
        )
    if not changed.rowcount:  # type: ignore[attr-defined]
        raise JobCancelled


def check_file(document_id: uuid.UUID, path: Path) -> None:
    """Scan a file and take it out of quarantine, or delete it. A file that failed is never opened."""
    with session_scope() as session:
        document = session.get_one(Document, document_id)
        key, status = document.storage_key, document.scan_status
        final_key = f"{document.user_id}/{document.id}.{document.file_type}"
    if status == ScanStatus.INFECTED:
        raise InfectedError(INFECTED)
    if scanner.enabled() and status != ScanStatus.CLEAN:
        set_progress(document_id, "Checking for viruses", 2)
        found = scanner.scan(path)
        if found:
            logger.warning("Document %s was blocked: the scanner found %s", document_id, found)
            _record_scan(document_id, ScanStatus.INFECTED, found, key)
            remove_files([key])
            raise InfectedError(INFECTED)
        status = ScanStatus.CLEAN
    elif status == ScanStatus.PENDING:
        # The scanner was turned off after this upload, which only the administrator can do.
        logger.warning("Document %s leaves quarantine without a scan", document_id)
        status = ScanStatus.NOT_SCANNED
    if key != final_key:
        get_storage().save(final_key, path)
    _record_scan(document_id, status, None, final_key)
    if key != final_key:
        remove_files([key])


def _record_scan(document_id: uuid.UUID, status: ScanStatus, found: str | None, key: str) -> None:
    with session_scope() as session:
        document = session.get(Document, document_id, with_for_update=True)
        gone = document is None
        if document is not None:
            document.scan_status, document.scan_result, document.storage_key = status, found, key
            if status in (ScanStatus.CLEAN, ScanStatus.INFECTED):
                document.scanned_at = utcnow()
    if gone:
        # Deleted meanwhile. That request removed only the file it knew about.
        remove_files([key])
        raise JobCancelled


def process_document(document_id: uuid.UUID) -> None:
    with session_scope() as session:
        document = session.get(Document, document_id)
        if document is None or document.status not in UNFINISHED:
            return
        document.status = DocumentStatus.PROCESSING
        document.stage, document.progress, document.error_message = "Reading the file", 2, None
        user_id, key, file_type = document.user_id, document.storage_key, document.file_type

    last = 0

    def on_page(done: int, total: int) -> None:
        nonlocal last
        progress = 2 + 38 * done // total
        if progress >= last + 5:
            last = progress
            set_progress(document_id, f"Reading page {done} of {total}", progress)

    # On Windows a PDF that failed to open can stay locked; that must not hide the real error.
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        path = Path(folder) / f"source.{file_type}"
        get_storage().fetch(key, path)
        check_file(document_id, path)
        units = extract_isolated(path, file_type, on_page)

    chunks = chunk_units(units)
    if not chunks:
        # Headings alone, such as a single title slide, still deserve to be searchable.

        chunks = [Chunk(i, None, u.text) for i, u in enumerate(units) if u.text]

    gateway = AIGateway(user_id)
    vectors: list[list[float]] = []
    for start in range(0, len(chunks), EMBED_BATCH):
        batch = chunks[start : start + EMBED_BATCH]
        set_progress(document_id, "Making it searchable", 40 + 55 * start // len(chunks))
        vectors += gateway.embed([f"{c.section or ''}\n{c.text}".strip() for c in batch], "index")

    with session_scope() as session:
        document = session.get(Document, document_id, with_for_update=True)
        if document is None or document.status != DocumentStatus.PROCESSING:
            raise JobCancelled
        session.execute(delete(DocumentNote).where(DocumentNote.document_id == document_id))
        session.execute(delete(DocumentPage).where(DocumentPage.document_id == document_id))
        pages = [
            DocumentPage(
                id=uuid.uuid4(), document_id=document_id, position=position,
                label=unit.label[:200], page_number=unit.page_number, text=unit.text, ocr=unit.ocr,
            )
            for position, unit in enumerate(units, start=1)
        ]  # fmt: skip
        session.add_all(pages)
        session.flush()
        session.add_all(
            DocumentChunk(
                user_id=user_id,
                document_id=document_id,
                page_id=pages[chunk.unit_index].id,
                chunk_index=index,
                section=chunk.section,
                text=chunk.text,
                embedding=vector,
                embedding_model=get_embedder().model,
            )
            for index, (chunk, vector) in enumerate(zip(chunks, vectors, strict=True))
        )
        document.status = DocumentStatus.COMPLETED
        document.stage, document.progress = None, 100
        document.page_count = len(units)
        document.word_count = sum(len(u.text.split()) for u in units)
        document.used_ocr = any(u.ocr for u in units)
        document.processed_at = utcnow()


def mark_failed(document_id: uuid.UUID, message: str) -> None:
    with session_scope() as session:
        session.execute(
            update(Document)
            .where(Document.id == document_id, Document.status.in_(UNFINISHED))
            .values(status=DocumentStatus.FAILED, stage=None, error_message=message)
        )


def failure_message(exc: Exception) -> str:
    if isinstance(exc, SoftTimeLimitExceeded):
        return "This took too long and was stopped. Try a smaller document or section."
    return "Processing failed because of an unexpected error. Try again."
