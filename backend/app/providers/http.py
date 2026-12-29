"""One retry policy and one set of error messages for every AI provider.

The vendor SDKs' own retries are turned off. They obey a server's Retry-After header however long it is,
which could leave a person waiting for an answer for hours.
"""

import logging
import random
import re
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from types import ModuleType
from typing import Any, TypeVar

import httpx
import httpx2

from app.core.config import get_settings
from app.core.errors import ProviderError

logger = logging.getLogger(__name__)
T = TypeVar("T")
MAX_WAIT_SECONDS = 15.0
# Seen in error codes and messages when a request can only succeed after someone pays or raises a limit.
_OUT_OF_CREDIT = re.compile(r"insufficient_quota|credit balance|billing|spend_limit", re.I)
_TOO_LONG = re.compile(r"context_length|prompt is too long|maximum context|too many tokens", re.I)


def with_retry(call: Callable[[], T]) -> T:
    """Repeat a call that failed for a passing reason, waiting a little longer each time.

    When the provider asks for a longer wait than a reader would accept, the error is raised with
    `retry_after` set, so background jobs can come back later.
    """
    retries = get_settings().ai_max_retries
    for attempt in range(retries + 1):
        try:
            return call()
        except ProviderError as exc:
            wait = exc.retry_after if exc.retry_after is not None else 0.5 * 2**attempt
            if not exc.retryable or exc.timed_out or attempt == retries or wait > MAX_WAIT_SECONDS:
                raise
            logger.warning("AI provider call failed (%s); retrying in %.1fs", exc.message, wait)
            # Spread out, so many jobs that failed together do not all return at once.
            time.sleep(wait * random.uniform(1, 1.25))  # noqa: S311
    raise AssertionError("unreachable")


@contextmanager
def translate_errors(sdk: ModuleType, key_name: str) -> Iterator[None]:
    """Turn errors from the Anthropic or OpenAI SDK, which share their class names, into ours."""
    try:
        yield
    except sdk.APIStatusError as exc:
        # The body says why, for the log. It is not shown to people: it can name the account.
        logger.warning("AI provider returned %s: %s", exc.status_code, str(exc)[:500])
        detail = f"{getattr(exc, 'code', None) or ''} {exc}"
        raise status_error(exc.status_code, detail, exc.response.headers, key_name) from exc
    except (sdk.APITimeoutError, httpx2.TimeoutException) as exc:
        raise ProviderError(
            "The AI service took too long to respond. Try again.", timed_out=not _connecting(exc)
        ) from exc
    except (sdk.APIConnectionError, httpx2.HTTPError) as exc:
        # httpx2 errors arrive unwrapped when a connection breaks in the middle of a stream.
        raise ProviderError("Cannot reach the AI service. Check the network connection.") from exc


def _connecting(exc: BaseException) -> bool:
    cause = exc.__cause__ or exc
    return isinstance(cause, httpx2.ConnectTimeout | httpx.ConnectTimeout)


def status_error(status: int, detail: str, headers: Any, key_name: str) -> ProviderError:
    if status == 402 or (status in (400, 403, 429) and _OUT_OF_CREDIT.search(detail)):
        return ProviderError(
            "The AI service account has run out of credit or reached its spending limit.", retryable=False
        )
    if status in (401, 403):
        return ProviderError(f"The AI service rejected its credentials. Check {key_name}.", retryable=False)
    if status == 404:
        return ProviderError("The configured AI model does not exist. Check the model name.", retryable=False)
    if status == 413 or (status == 400 and _TOO_LONG.search(detail)):
        return ProviderError("This request is too long for the configured AI model.", retryable=False)
    if status == 429:
        return ProviderError(
            "The AI service is busy. Try again in a minute.", retry_after=_retry_after(headers)
        )
    if status in (408, 409) or status >= 500:
        return ProviderError(
            "The AI service is having problems. Try again shortly.", retry_after=_retry_after(headers)
        )
    return ProviderError("The AI service could not process this request.", retryable=False)


def _retry_after(headers: Any) -> float | None:
    try:
        return max(0.0, float(headers.get("retry-after", "")))
    except ValueError:  # absent, or the rarely used date form
        return None
