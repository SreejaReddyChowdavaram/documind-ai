"""Claude through the official Anthropic SDK."""

from collections.abc import Iterator

import anthropic
from pydantic import ValidationError

from app.core.config import get_settings
from app.core.errors import InvalidOutputError, ProviderError
from app.providers.base import ChatMessage, SchemaT, Usage
from app.providers.http import translate_errors, with_retry

# Current Claude models think before answering and that counts against max_tokens, so a tight cap
# would cut the visible answer short. Answer length is controlled by the prompt instead.
MIN_MAX_TOKENS = 16_000
KEY = "ANTHROPIC_API_KEY"


def _check_stop_reason(stop_reason: str | None) -> None:
    if stop_reason == "refusal":
        raise ProviderError("The AI service declined to answer this request.", retryable=False)
    if stop_reason in ("schema_enforcement_failed", "max_tokens"):
        raise InvalidOutputError()


class AnthropicLLM:
    name = "anthropic"

    def __init__(self, model: str):
        settings = get_settings()
        if not settings.anthropic_api_key:
            raise ProviderError(f"AI is not set up: {KEY} is missing.", retryable=False)
        self.model = model
        self._client = anthropic.Anthropic(
            api_key=settings.anthropic_api_key,
            timeout=anthropic.Timeout(
                settings.ai_timeout_seconds, connect=settings.ai_connect_timeout_seconds
            ),
            max_retries=0,
        )

    def stream(
        self, system: str, messages: list[ChatMessage], max_tokens: int, usage: Usage
    ) -> Iterator[str]:
        def open_stream() -> tuple:
            with translate_errors(anthropic, KEY):
                manager = self._client.messages.stream(
                    model=self.model,
                    max_tokens=max(max_tokens, MIN_MAX_TOKENS),
                    system=system,
                    messages=messages,  # type: ignore[arg-type]
                )
                return manager, manager.__enter__()

        # Only opening is retried. Once text has been shown, starting over would repeat it.
        manager, stream = with_retry(open_stream)
        try:
            with translate_errors(anthropic, KEY):
                yield from stream.text_stream
                final = stream.get_final_message()
        finally:
            manager.__exit__(None, None, None)
        usage.input_tokens = final.usage.input_tokens
        usage.output_tokens = final.usage.output_tokens
        if final.stop_reason is None:
            raise ProviderError("The AI service stopped before finishing. Try again.")
        if final.stop_reason == "refusal":
            _check_stop_reason("refusal")

    def generate_json(
        self, system: str, messages: list[ChatMessage], schema: type[SchemaT], max_tokens: int, usage: Usage
    ) -> SchemaT:
        def send() -> anthropic.types.ParsedMessage[SchemaT]:
            with translate_errors(anthropic, KEY):
                return self._client.messages.parse(
                    model=self.model,
                    max_tokens=max(max_tokens, MIN_MAX_TOKENS),
                    system=system,
                    messages=messages,  # type: ignore[arg-type]
                    output_format=schema,
                )

        try:
            response = with_retry(send)
        except ValidationError as exc:
            raise InvalidOutputError() from exc
        usage.input_tokens = response.usage.input_tokens
        usage.output_tokens = response.usage.output_tokens
        _check_stop_reason(response.stop_reason)
        if response.parsed_output is None:
            raise InvalidOutputError()
        return response.parsed_output
