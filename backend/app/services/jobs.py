"""Hands work to the background queue."""

import logging
import uuid

from celery import Task
from kombu.exceptions import OperationalError
from redis.exceptions import RedisError

logger = logging.getLogger(__name__)


class JobCancelled(Exception):
    """The record was cancelled, deleted or started again, so this run must stop without changing it."""


QUEUE_DOWN = "Background processing is unavailable right now. Try again in a few minutes."


def enqueue(task: Task, *args: uuid.UUID | str) -> bool:
    """Return False when the queue cannot be reached, so the caller can mark the record as failed."""
    try:
        task.delay(*(str(arg) for arg in args))
    except (OperationalError, RedisError, ConnectionError):
        logger.exception("Could not queue %s", task.name)
        return False
    return True
