"""The only path from services to AI providers. Enforces the daily quota and records every call."""

import time
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from datetime import time as day_time

from sqlalchemy import func, select

from app.core.config import EMBEDDING_DIM, get_settings
from app.core.errors import ProviderError, RateLimitedError
from app.core.lease import Busy, lease
from app.db.base import session_scope
from app.db.models import UsageRecord
from app.providers.base import ChatMessage, SchemaT, Usage
from app.providers.registry import get_embedder, get_llm

EMBED_BATCH = 16
MAX_WAIT = 90  # seconds a person waits for the model before being told that it is busy


def start_of_today() -> datetime:
    return datetime.combine(datetime.now(UTC).date(), day_time.min, tzinfo=UTC)


def tokens_used_today(user_id: uuid.UUID) -> int:
    with session_scope() as session:
        total = session.scalar(
            select(func.sum(UsageRecord.input_tokens + UsageRecord.output_tokens)).where(
                UsageRecord.user_id == user_id, UsageRecord.created_at >= start_of_today()
            )
        )
    return int(total or 0)


class AIGateway:
    """`urgent` is for a person waiting on the answer. Background jobs let those go first."""

    def __init__(self, user_id: uuid.UUID, urgent: bool = False):
        self.user_id = user_id
        self.urgent = urgent
        self.total = Usage()

    def check_quota(self) -> None:
        if tokens_used_today(self.user_id) >= get_settings().daily_token_limit:
            raise RateLimitedError(
                "You have reached today's AI usage limit. It resets at midnight UTC.", code="quota_exceeded"
            )

    def embed(self, texts: list[str], operation: str) -> list[list[float]]:
        self.check_quota()
        embedder = get_embedder()
        vectors: list[list[float]] = []
        for start in range(0, len(texts), EMBED_BATCH):
            batch = texts[start : start + EMBED_BATCH]
            with self._record(operation, embedder.name, embedder.model, embedding=True) as usage:
                result = embedder.embed(batch, usage)
                if len(result) != len(batch):
                    raise ProviderError("The embedding service returned an incomplete result. Try again.")
                if any(len(vector) != EMBEDDING_DIM for vector in result):
                    raise ProviderError(
                        f"The embedding model must return {EMBEDDING_DIM} numbers per text. Check EMBEDDING_MODEL.",
                        retryable=False,
                    )
            vectors += result
        return vectors

    def stream(
        self, operation: str, system: str, messages: list[ChatMessage], max_tokens: int
    ) -> Iterator[str]:
        self.check_quota()
        llm = get_llm()
        with self._turn(), self._record(operation, llm.name, llm.model) as usage:
            yield from llm.stream(system, messages, max_tokens, usage)

    def complete(self, operation: str, system: str, prompt: str, max_tokens: int) -> str:
        return "".join(self.stream(operation, system, [{"role": "user", "content": prompt}], max_tokens))

    def generate_json(
        self, operation: str, system: str, prompt: str, schema: type[SchemaT], max_tokens: int
    ) -> SchemaT:
        self.check_quota()
        llm = get_llm()
        with self._turn(), self._record(operation, llm.name, llm.model) as usage:
            return llm.generate_json(system, [{"role": "user", "content": prompt}], schema, max_tokens, usage)

    @contextmanager
    def _turn(self) -> Iterator[None]:
        """Wait for a place at the model, so that requests queue here, where people can go first.

        Ollama works through its own queue in order of arrival. Without this an answer would wait for every
        background request that came before it.
        """
        slots = get_settings().llm_slots
        if not self.urgent:
            slots = max(1, slots - 1)
        try:
            with lease("llm", slots, urgent=self.urgent, wait=MAX_WAIT if self.urgent else None):
                yield
        except Busy:
            raise ProviderError("The AI model is busy with other questions. Try again in a minute.") from None

    @contextmanager
    def _record(self, operation: str, provider: str, model: str, embedding: bool = False) -> Iterator[Usage]:
        usage = Usage()
        started = time.perf_counter()
        success = False
        try:
            yield usage
            success = True
        except GeneratorExit:
            # The reader stopped the answer. That is a completed call, not a provider failure.
            success = True
            raise
        finally:
            settings = get_settings()
            if embedding:
                cost = usage.input_tokens * settings.embedding_price_per_mtok
            else:
                cost = (
                    usage.input_tokens * settings.llm_input_price_per_mtok
                    + usage.output_tokens * settings.llm_output_price_per_mtok
                )
            self.total.input_tokens += usage.input_tokens
            self.total.output_tokens += usage.output_tokens
            with session_scope() as session:
                session.add(
                    UsageRecord(
                        user_id=self.user_id,
                        operation=operation,
                        provider=provider,
                        model=model,
                        input_tokens=usage.input_tokens,
                        output_tokens=usage.output_tokens,
                        cost_usd=cost / 1_000_000,
                        latency_ms=int((time.perf_counter() - started) * 1000),
                        success=success,
                    )
                )
