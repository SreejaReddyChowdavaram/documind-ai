from celery import Celery
from kombu import Queue

from app.core.config import get_settings
from app.core.logging import configure_logging

settings = get_settings()
celery_app = Celery("documind", broker=settings.redis_url, include=["app.worker.tasks"])
celery_app.conf.update(
    task_ignore_result=True,  # PostgreSQL holds job state; nothing reads Celery results
    task_acks_late=True,  # a job interrupted by a crash is delivered again
    task_reject_on_worker_lost=True,
    worker_prefetch_multiplier=1,
    # Longer than any job, so a running one is not handed to a second worker.
    broker_transport_options={"visibility_timeout": 4 * 3600},
    task_time_limit=3 * 3600,
    broker_connection_retry_on_startup=True,
    # Short tasks have their own queue, so that a password reset never waits behind a long document. A worker
    # started without -Q takes both.
    task_queues=[Queue("celery"), Queue("quick")],
    task_default_queue="celery",
    task_routes={"send_account_email": {"queue": "quick"}, "delete_file": {"queue": "quick"}},
    # Fail quickly when Redis is down, so an upload request returns an error instead of hanging.
    task_publish_retry_policy={"max_retries": 2, "interval_start": 0.2, "interval_max": 0.5},
    worker_hijack_root_logger=False,
)
configure_logging(json_output=settings.is_production, secrets=settings.secrets)
