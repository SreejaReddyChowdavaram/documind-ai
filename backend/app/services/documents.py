"""Uploading, organising and deleting documents."""

import hashlib
import logging
import re
import tempfile
import uuid
from collections.abc import Iterable
from pathlib import Path
from typing import BinaryIO, Literal

from sqlalchemy import delete, func, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app.core.config import get_settings
from app.core.errors import ConflictError, NotFoundError, PayloadTooLargeError, RateLimitedError
from app.db.models import (
    Collection,
    Document,
    DocumentChunk,
    DocumentPage,
    DocumentStatus,
    ScanStatus,
    Summary,
    collection_documents,
)
from app.services import activity, processing, scanner
from app.services.ai import start_of_today
from app.services.file_types import detect_file_type
from app.services.files import remove_files
from app.services.jobs import QUEUE_DOWN, enqueue
from app.services.storage import get_storage
from app.worker import tasks

logger = logging.getLogger(__name__)
Sort = Literal["newest", "oldest", "title", "size"]


def get_document(session: Session, user_id: uuid.UUID, document_id: uuid.UUID) -> Document:
    """Someone else's document is reported as missing, so ids cannot be probed."""
    document = session.scalar(
        select(Document)
        .options(selectinload(Document.collections))
        .where(Document.id == document_id, Document.user_id == user_id)
    )
    if document is None:
        raise NotFoundError("This document does not exist or was deleted.")
    return document


def get_ready_documents(session: Session, user_id: uuid.UUID, ids: Iterable[uuid.UUID]) -> list[Document]:
    """Load documents the user owns, and refuse if any is missing or not searchable yet."""
    wanted = list(dict.fromkeys(ids))
    found = {
        d.id: d
        for d in session.scalars(select(Document).where(Document.user_id == user_id, Document.id.in_(wanted)))
    }
    if len(found) != len(wanted):
        raise NotFoundError("One of the selected documents does not exist or was deleted.")
    waiting = [d.title for d in found.values() if d.status != DocumentStatus.COMPLETED]
    if waiting:
        raise ConflictError(
            f"“{waiting[0]}” is not ready yet. Wait until it has been processed.", code="document_not_ready"
        )
    return [found[i] for i in wanted]


def list_documents(
    session: Session, user_id: uuid.UUID, *, search: str | None, status: DocumentStatus | None,
    file_type: str | None, tag: str | None, collection_id: uuid.UUID | None, sort: Sort, limit: int, offset: int,
) -> tuple[list[Document], int]:  # fmt: skip
    query = select(Document).where(Document.user_id == user_id)
    if search:
        pattern = "%" + re.sub(r"([%_\\])", r"\\\1", search.strip()) + "%"
        query = query.where(or_(Document.title.ilike(pattern), Document.original_filename.ilike(pattern)))
    if status:
        query = query.where(Document.status == status)
    if file_type:
        query = query.where(Document.file_type == file_type)
    if tag:
        query = query.where(Document.tags.contains([tag.lower()]))
    if collection_id:
        query = query.where(Document.collections.any(Collection.id == collection_id))
    total = session.scalar(select(func.count()).select_from(query.subquery())) or 0
    order = {
        "newest": Document.created_at.desc(),
        "oldest": Document.created_at.asc(),
        "title": func.lower(Document.title).asc(),
        "size": Document.size_bytes.desc(),
    }[sort]
    rows = session.scalars(
        query.options(selectinload(Document.collections))
        .order_by(order, Document.id)
        .limit(limit)
        .offset(offset)
    )
    return list(rows), total


def list_tags(session: Session, user_id: uuid.UUID) -> list[str]:
    tag = func.unnest(Document.tags).label("tag")
    return list(session.scalars(select(tag).where(Document.user_id == user_id).distinct().order_by(tag)))


def storage_used(session: Session, user_id: uuid.UUID) -> int:
    return int(session.scalar(select(func.sum(Document.size_bytes)).where(Document.user_id == user_id)) or 0)


def uploads_today(session: Session, user_id: uuid.UUID) -> int:
    query = select(func.count()).where(Document.user_id == user_id, Document.created_at >= start_of_today())
    return session.scalar(query) or 0


def upload(
    session: Session, user_id: uuid.UUID, filename: str, stream: BinaryIO, content_type: str | None = None
) -> Document:
    settings = get_settings()
    filename = _safe_name(filename)
    if uploads_today(session, user_id) >= settings.daily_upload_limit:
        raise RateLimitedError(
            "You have reached today's upload limit. It resets at midnight UTC.", code="quota_exceeded"
        )

    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "upload"
        size, digest = _receive(stream, path, settings.max_upload_mb)
        file_type = detect_file_type(path, filename, content_type)
        existing = session.scalar(
            select(Document).where(Document.user_id == user_id, Document.sha256 == digest)
        )
        if existing:
            raise _duplicate(existing)
        if storage_used(session, user_id) + size > settings.storage_quota_mb * 1024 * 1024:
            raise PayloadTooLargeError(
                f"This file would exceed your {settings.storage_quota_mb} MB of storage. Delete documents to free space.",
                code="storage_full",
            )
        document = Document(
            id=uuid.uuid4(), user_id=user_id, title=Path(filename).stem[:255] or "Untitled",
            original_filename=filename, file_type=file_type, size_bytes=size, sha256=digest,
            storage_key="", status=DocumentStatus.UPLOADED,
        )  # fmt: skip
        key = f"{user_id}/{document.id}.{file_type}"
        if scanner.enabled():
            # Kept apart until the worker has scanned it. Nothing reads or serves it from here.
            key, document.scan_status = f"quarantine/{key}", ScanStatus.PENDING
        document.storage_key = key
        get_storage().save(key, path)
        session.add(document)
        try:
            activity.record(session, user_id, "uploaded", document.title, f"/library/{document.id}")
            session.commit()
        except IntegrityError:
            # The same file was uploaded twice at once and the other request finished first.
            session.rollback()
            remove_files([key])
            other = session.scalar(
                select(Document).where(Document.user_id == user_id, Document.sha256 == digest)
            )
            if other is None:
                raise
            raise _duplicate(other) from None
        except Exception:
            session.rollback()
            remove_files([key])
            raise
    _queue(session, document, tasks.process_document)
    return document


def _duplicate(existing: Document) -> ConflictError:
    return ConflictError(
        f"You already uploaded this file as “{existing.title}”.",
        code="duplicate_document",
        details={"document_id": str(existing.id)},
    )


def _safe_name(filename: str) -> str:
    """Keep only the last path part and printable characters. Used for display, never as a path."""
    name = re.split(r"[\\/]", filename or "")[-1]
    name = "".join(ch for ch in name if ch.isprintable()).strip()
    stem, dot, extension = name.rpartition(".")
    return f"{stem[:200]}{dot}{extension[:20]}" if dot else name[:200]


def _receive(stream: BinaryIO, path: Path, max_mb: int) -> tuple[int, str]:
    digest, size = hashlib.sha256(), 0
    with path.open("wb") as target:
        while block := stream.read(1024 * 1024):
            size += len(block)
            if size > max_mb * 1024 * 1024:
                raise PayloadTooLargeError(f"This file is larger than the {max_mb} MB limit.")
            digest.update(block)
            target.write(block)
    return size, digest.hexdigest()


def _queue(session: Session, document: Document, task: object) -> None:
    # Set before queueing: a fast worker could otherwise have its "processing" overwritten.
    document.status, document.stage = DocumentStatus.QUEUED, "Waiting to start"
    document.error_message, document.progress = None, 0
    session.commit()
    if not enqueue(task, document.id):  # type: ignore[arg-type]
        document.status, document.stage, document.error_message = DocumentStatus.FAILED, None, QUEUE_DOWN
        session.commit()


def reprocess(session: Session, user_id: uuid.UUID, document_id: uuid.UUID) -> Document:
    document = get_document(session, user_id, document_id)
    if document.scan_status == ScanStatus.INFECTED:
        raise ConflictError(processing.INFECTED, code="infected")
    # Safe for a job that looks stuck too: the worker's lock stops the same document running twice.
    _queue(session, document, tasks.process_document)
    return document


def cancel(session: Session, user_id: uuid.UUID, document_id: uuid.UUID) -> Document:
    """The worker notices at its next progress update and stops. The file is kept for another try."""
    document = get_document(session, user_id, document_id)
    session.refresh(document, with_for_update=True)
    if document.status not in processing.UNFINISHED:
        raise ConflictError("This document isn't being processed any more.", code="not_running")
    document.status, document.stage, document.error_message = DocumentStatus.CANCELLED, None, None
    return document


def readable(document: Document) -> Document:
    """Refuse to hand out a file that is waiting for its virus scan or failed it."""
    if document.scan_status == ScanStatus.INFECTED:
        raise ConflictError(processing.INFECTED, code="infected")
    if document.scan_status == ScanStatus.PENDING:
        raise ConflictError("This file hasn't been checked for viruses yet.", code="not_scanned")
    return document


def delete_document(session: Session, user_id: uuid.UUID, document_id: uuid.UUID) -> None:
    document = get_document(session, user_id, document_id)
    key = document.storage_key
    activity.record(session, user_id, "deleted", document.title)
    # Summaries link to documents through a join table, so the foreign keys would only unlink them.
    # Their text comes from this document, so they have to go as well.
    session.execute(delete(Summary).where(Summary.documents.any(Document.id == document_id)))
    session.delete(document)
    session.commit()
    remove_files([key])


def list_pages(
    session: Session, document: Document, limit: int, offset: int
) -> tuple[list[DocumentPage], int]:
    query = select(DocumentPage).where(DocumentPage.document_id == document.id)
    rows = session.scalars(query.order_by(DocumentPage.position).limit(limit).offset(offset))
    return list(rows), document.page_count or 0


def list_sections(session: Session, document: Document) -> list[str]:
    query = (
        select(DocumentChunk.section)
        .where(DocumentChunk.document_id == document.id, DocumentChunk.section.is_not(None))
        .group_by(DocumentChunk.section)
        .order_by(func.min(DocumentChunk.chunk_index))
    )
    return [s for s in session.scalars(query) if s]


# --- Collections ------------------------------------------------------------------------------


def get_collection(session: Session, user_id: uuid.UUID, collection_id: uuid.UUID) -> Collection:
    collection = session.scalar(
        select(Collection).where(Collection.id == collection_id, Collection.user_id == user_id)
    )
    if collection is None:
        raise NotFoundError("This collection does not exist or was deleted.")
    return collection


def save_collection(session: Session, collection: Collection) -> Collection:
    session.add(collection)
    try:
        session.flush()
    except IntegrityError as exc:
        session.rollback()
        raise ConflictError("You already have a collection with this name.", code="name_taken") from exc
    return collection


def add_to_collection(session: Session, collection: Collection, ids: list[uuid.UUID]) -> None:
    owned = list(
        session.scalars(
            select(Document.id).where(Document.user_id == collection.user_id, Document.id.in_(ids))
        )
    )
    if len(owned) != len(set(ids)):
        raise NotFoundError("One of the selected documents does not exist or was deleted.")
    session.execute(
        insert(collection_documents)
        .values([{"collection_id": collection.id, "document_id": i} for i in owned])
        .on_conflict_do_nothing()
    )
    session.expire(collection, ["documents"])
