"""Limits how many holders something may have at once, across all API and worker processes.

Each holder is a member of a sorted set in Redis, scored with the time its claim ends. A thread keeps
extending it, so a process that crashes loses its claim within seconds instead of blocking everyone.
"""

import logging
import random
import threading
import time
import uuid
from collections.abc import Iterator
from contextlib import contextmanager

import redis

from app.core.rate_limit import get_redis

logger = logging.getLogger(__name__)
TTL = 30
# People waiting go before background work. Background work also never takes the last `reserve` places.
_ACQUIRE = """
local now = tonumber(redis.call('TIME')[1])
redis.call('ZREMRANGEBYSCORE', KEYS[1], '-inf', now)
redis.call('ZREMRANGEBYSCORE', KEYS[2], '-inf', now)
local member, urgent = ARGV[1], ARGV[2] == '1'
local slots, ttl = tonumber(ARGV[3]), tonumber(ARGV[4])
if (urgent or redis.call('ZCARD', KEYS[2]) == 0) and redis.call('ZCARD', KEYS[1]) < slots then
  redis.call('ZADD', KEYS[1], now + ttl, member)
  redis.call('ZREM', KEYS[2], member)
  redis.call('EXPIRE', KEYS[1], ttl * 2)
  return 1
end
if ARGV[5] == '1' then
  redis.call('ZADD', KEYS[2], now + 5, member)
  redis.call('EXPIRE', KEYS[2], 10)
end
return 0
"""
_EXTEND = """
local now = tonumber(redis.call('TIME')[1])
redis.call('ZADD', KEYS[1], 'XX', now + tonumber(ARGV[2]), ARGV[1])
redis.call('EXPIRE', KEYS[1], tonumber(ARGV[2]) * 2)
"""


class Busy(Exception):
    """No place became free in time."""


@contextmanager
def lease(name: str, slots: int, *, urgent: bool = True, wait: float | None = 0) -> Iterator[None]:
    """Hold one of `slots` places. Waits up to `wait` seconds, or for as long as it takes when None."""
    active, waiting, member = f"lease:{name}", f"lease:{name}:waiting", uuid.uuid4().hex
    deadline = None if wait is None else time.monotonic() + wait
    try:
        client = get_redis()
        while not client.eval(
            _ACQUIRE, 2, active, waiting, member, int(urgent), slots, TTL, int(urgent and wait != 0)
        ):
            if deadline is not None and time.monotonic() >= deadline:
                client.zrem(waiting, member)
                raise Busy
            time.sleep(random.uniform(0.1, 0.2) if urgent else random.uniform(0.3, 0.7))  # noqa: S311
    except redis.RedisError:
        # Losing a limit for a while is better than refusing all work.
        logger.warning("Redis is unavailable; continuing without the limit on %s", name.partition(":")[0])
        yield
        return

    released = threading.Event()

    def extend() -> None:
        while not released.wait(TTL / 3):
            try:
                client.eval(_EXTEND, 1, active, member, TTL)
            except redis.RedisError:
                logger.warning("Could not extend a lease; trying again")

    threading.Thread(target=extend, name="lease", daemon=True).start()
    try:
        yield
    finally:
        released.set()
        try:
            client.zrem(active, member)
        except redis.RedisError:
            logger.warning("Could not release a lease; it ends by itself in %s seconds", TTL)


def holders(name: str) -> int:
    return int(get_redis().zcard(f"lease:{name}"))  # type: ignore[arg-type]
