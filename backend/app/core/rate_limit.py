"""Fixed-window rate limiting shared by all API processes through Redis."""

import logging
import threading
import time
from collections.abc import Callable

import redis
from fastapi import Request

from app.core.config import get_settings
from app.core.errors import RateLimitedError

logger = logging.getLogger(__name__)
_client: redis.Redis | None = None
_local: dict[str, tuple[int, float]] = {}  # count and end of window, used while Redis is down
_local_lock = threading.Lock()


def get_redis() -> redis.Redis:
    global _client
    if _client is None:
        _client = redis.Redis.from_url(
            get_settings().redis_url, socket_connect_timeout=1, socket_timeout=2, decode_responses=True
        )
    return _client


def hit(key: str, limit: int, window_seconds: int) -> None:
    """Count one request and raise when the window is full.

    If Redis is down each API process counts for itself. That is looser, but password and code guessing stay
    limited without locking everyone out.
    """
    if not get_settings().rate_limit_enabled:
        return
    redis_key = f"rl:{key}"
    try:
        pipe = get_redis().pipeline()
        pipe.incr(redis_key)
        pipe.expire(redis_key, window_seconds, nx=True)
        pipe.ttl(redis_key)
        count, _, ttl = pipe.execute()
    except redis.RedisError:
        logger.warning("Redis is unavailable; counting requests in this process")
        count, ttl = _count_locally(redis_key, window_seconds)
    if count > limit:
        wait = max(int(ttl), 1)
        raise RateLimitedError(
            f"Too many requests. Try again in {wait} seconds.", details={"retry_after": wait}
        )


def _count_locally(key: str, window_seconds: int) -> tuple[int, int]:
    now = time.monotonic()
    with _local_lock:
        if len(_local) > 10_000:
            for old in [k for k, (_, ends) in _local.items() if ends <= now]:
                del _local[old]
        count, ends = _local.get(key, (0, 0.0))
        if ends <= now:
            count, ends = 0, now + window_seconds
        _local[key] = (count + 1, ends)
        return count + 1, int(ends - now) + 1


def limit_by_ip(scope: str, limit: int, window_seconds: int) -> Callable[[Request], None]:
    def dependency(request: Request) -> None:
        host = request.client.host if request.client else "unknown"
        hit(f"{scope}:{host}", limit, window_seconds)

    return dependency
