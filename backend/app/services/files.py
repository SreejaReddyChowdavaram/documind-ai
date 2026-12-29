import logging

from app.services.jobs import enqueue
from app.services.storage import get_storage

logger = logging.getLogger(__name__)


def remove_files(keys: list[str]) -> None:
    """Remove stored files, handing any failure to the queue so private files are not left behind."""
    from app.worker.tasks import delete_file  # the tasks use the services that use this

    for key in keys:
        try:
            get_storage().delete(key)
        except Exception:
            logger.exception("Could not delete a stored file now; it will be retried")
            enqueue(delete_file, key)
