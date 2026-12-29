"""Background jobs. The database holds their state; the queue only says that there is something to do.

Every job may be delivered twice, or again after a crash, so each one first checks what its record says.
"""

import hashlib
import logging
import random
import uuid
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import Any

from celery.signals import worker_ready
from sqlalchemy import select, text, update

from app.core.config import get_settings
from app.core.errors import AppError, ProviderError
from app.db.base import get_engine, session_scope
from app.db.models import Document, FlashcardDeck, JobStatus, Quiz, Summary
from app.services import mail, processing, study, summaries
from app.services.extraction import ExtractionError
from app.services.jobs import JobCancelled, enqueue
from app.services.scanner import ScannerError
from app.services.storage import StorageError, get_storage
from app.worker.celery_app import celery_app

logger = logging.getLogger(__name__)
MAX_RETRIES = 3
MAX_WAIT = 3600
RUNNING = (JobStatus.QUEUED, JobStatus.PROCESSING)
_limits = get_settings()
DOCUMENT_LIMIT = _limits.document_timeout_minutes * 60
GENERATION_LIMIT = _limits.generation_timeout_minutes * 60


def _key(*parts: object) -> int:
    return int.from_bytes(hashlib.sha256(repr(parts).encode()).digest()[:8], signed=True)


@contextmanager
def _exclusive(record_id: uuid.UUID, user_id: uuid.UUID) -> Iterator[bool]:
    """Let one worker handle a record, and give one person only a share of the workers.

    These are PostgreSQL advisory locks, which are dropped when the connection ends, so a worker that dies
    never leaves anything locked.
    """
    slots = [_key("user", user_id, slot) for slot in range(get_settings().max_jobs_per_user)]
    with get_engine().connect().execution_options(isolation_level="AUTOCOMMIT") as connection:

        def lock(key: int) -> bool:
            return bool(connection.scalar(text("SELECT pg_try_advisory_lock(:key)"), {"key": key}))

        try:
            yield lock(_key("record", record_id)) and any(lock(slot) for slot in slots)
        finally:
            connection.execute(text("SELECT pg_advisory_unlock_all()"))


def _run(
    task: Any, model: Any, record_id: str, work: Callable[[uuid.UUID], None], fail: Callable[[uuid.UUID, str], None]
) -> None:  # fmt: skip
    identifier = uuid.UUID(record_id)
    with session_scope() as session:
        user_id = session.scalar(select(model.user_id).where(model.id == identifier))
    if user_id is None:
        return
    retry: Exception | None = None
    with _exclusive(identifier, user_id) as allowed:
        if allowed:
            try:
                work(identifier)
            except JobCancelled:
                logger.info("Job for %s was cancelled", identifier)
            except (ProviderError, StorageError, ScannerError) as exc:
                if getattr(exc, "retryable", True) and task.request.retries < MAX_RETRIES:
                    retry = exc
                else:
                    fail(identifier, exc.message)
            except AppError as exc:
                fail(identifier, exc.message)
            except ExtractionError as exc:
                fail(identifier, str(exc))
            except Exception as exc:
                logger.exception("Job for %s failed", identifier)
                fail(identifier, processing.failure_message(exc))
    if not allowed:
        # Already running, or this person's share is in use. Others in the queue go first meanwhile.
        task.apply_async(
            args=[record_id], countdown=random.uniform(3, 8), retries=task.request.retries  # noqa: S311
        )  # fmt: skip
    elif retry:
        wait = max(5 * 3**task.request.retries, getattr(retry, "retry_after", None) or 0)
        raise task.retry(exc=retry, countdown=min(wait, MAX_WAIT), max_retries=MAX_RETRIES)


@celery_app.task(bind=True, name="process_document", soft_time_limit=DOCUMENT_LIMIT)
def process_document(self: Any, document_id: str) -> None:
    _run(self, Document, document_id, processing.process_document, processing.mark_failed)


def _generation(
    task: Any, model: type[Summary] | type[Quiz] | type[FlashcardDeck], record_id: str,
    generate: Callable[[uuid.UUID, Callable[[int], None]], None],
) -> None:  # fmt: skip
    def write(identifier: uuid.UUID, **values: Any) -> bool:
        with session_scope() as session:
            changed = session.execute(
                update(model).where(model.id == identifier, model.status.in_(RUNNING)).values(**values)
            )
        return bool(changed.rowcount)  # type: ignore[attr-defined]

    def work(identifier: uuid.UUID) -> None:
        if not write(identifier, status=JobStatus.PROCESSING, error_message=None):
            return

        def report(progress: int) -> None:
            if not write(identifier, progress=progress):
                raise JobCancelled

        generate(identifier, report)
        write(identifier, status=JobStatus.COMPLETED, progress=100)

    def fail(identifier: uuid.UUID, message: str) -> None:
        write(identifier, status=JobStatus.FAILED, error_message=message)

    _run(task, model, record_id, work, fail)


@celery_app.task(bind=True, name="generate_summary", soft_time_limit=GENERATION_LIMIT)
def generate_summary(self: Any, summary_id: str) -> None:
    _generation(self, Summary, summary_id, summaries.generate_summary)


@celery_app.task(bind=True, name="generate_quiz", soft_time_limit=GENERATION_LIMIT)
def generate_quiz(self: Any, quiz_id: str) -> None:
    _generation(self, Quiz, quiz_id, study.generate_quiz)


@celery_app.task(bind=True, name="generate_deck", soft_time_limit=GENERATION_LIMIT)
def generate_deck(self: Any, deck_id: str) -> None:
    _generation(self, FlashcardDeck, deck_id, study.generate_deck)


@celery_app.task(name="delete_file", autoretry_for=(Exception,), retry_backoff=30, max_retries=8)
def delete_file(storage_key: str) -> None:
    get_storage().delete(storage_key)


@celery_app.task(bind=True, name="send_account_email", max_retries=5)
def send_account_email(self: Any, kind: mail.Kind, address: str) -> None:
    try:
        mail.send_account_email(kind, address)
    except mail.MailError as exc:
        if exc.retryable and self.request.retries < self.max_retries:
            logger.warning("Email could not be sent and will be retried: %s", exc)
            raise self.retry(exc=exc, countdown=15 * 2**self.request.retries) from exc
        logger.error("Email could not be sent: %s", exc)


def resume_unfinished() -> int:
    """Queue again whatever a stopped worker or a restarted Redis left behind.

    Without this an interrupted job would wait hours until the queue gives up on the worker that had it.
    Queueing something that is also still in the queue is harmless: whichever comes second finds it done.
    """
    jobs = {Summary: generate_summary, Quiz: generate_quiz, FlashcardDeck: generate_deck}
    count = 0
    with session_scope() as session:
        for identifier in session.scalars(
            select(Document.id)
            .where(Document.status.in_(processing.UNFINISHED))
            .order_by(Document.created_at)
        ):
            count += enqueue(process_document, identifier)
        for model, task in jobs.items():
            rows = select(model.id).where(model.status.in_(RUNNING)).order_by(model.created_at)  # type: ignore[attr-defined]
            for identifier in session.scalars(rows):
                count += enqueue(task, identifier)
    return count


@worker_ready.connect
def _on_ready(sender: Any = None, **_: Any) -> None:
    # The worker for short tasks does not take these jobs, so it has nothing to resume.
    if any(queue.name == "celery" for queue in sender.task_consumer.queues):
        if count := resume_unfinished():
            logger.info("Queued %s unfinished jobs again", count)
        get_engine().dispose()
