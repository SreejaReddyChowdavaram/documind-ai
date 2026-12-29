"""OpenAI, and any service that speaks its API (set OPENAI_BASE_URL)."""

from collections.abc import Iterator

import openai
from pydantic import ValidationError

from app.core.config import EMBEDDING_DIM, get_settings
from app.core.errors import InvalidOutputError, ProviderError
from app.providers.base import ChatMessage, SchemaT, Usage
from app.providers.http import translate_errors, with_retry

KEY = "OPENAI_API_KEY"
DECLINED = "The AI service declined to answer this request."


def _client() -> openai.OpenAI:
    settings = get_settings()
    if not settings.openai_api_key:
        raise ProviderError(f"AI is not set up: {KEY} is missing.", retryable=False)
    return openai.OpenAI(
        api_key=settings.openai_api_key,
        base_url=settings.openai_base_url,
        timeout=openai.Timeout(settings.ai_timeout_seconds, connect=settings.ai_connect_timeout_seconds),
        max_retries=0,
    )


class OpenAILLM:
    name = "openai"

    def __init__(self, model: str):
        self.model = model
        self._client = _client()

    def _messages(self, system: str, messages: list[ChatMessage]) -> list:
        return [{"role": "system", "content": system}, *messages]

    def stream(
        self, system: str, messages: list[ChatMessage], max_tokens: int, usage: Usage
    ) -> Iterator[str]:
        def open_stream() -> openai.Stream:
            with translate_errors(openai, KEY):
                return self._client.chat.completions.create(
                    model=self.model,
                    messages=self._messages(system, messages),
                    max_completion_tokens=max_tokens,
                    stream=True,
                    stream_options={"include_usage": True},
                )

        # Only opening is retried. Once text has been shown, starting over would repeat it.
        stream = with_retry(open_stream)
        finish = None
        with stream, translate_errors(openai, KEY):
            for chunk in stream:
                if chunk.usage:
                    usage.input_tokens = chunk.usage.prompt_tokens
                    usage.output_tokens = chunk.usage.completion_tokens
                if chunk.choices:
                    finish = chunk.choices[0].finish_reason or finish
                    if chunk.choices[0].delta.content:
                        yield chunk.choices[0].delta.content
        if finish is None:
            raise ProviderError("The AI service stopped before finishing. Try again.")
        if finish == "content_filter":
            raise ProviderError(DECLINED, retryable=False)

    def generate_json(
        self, system: str, messages: list[ChatMessage], schema: type[SchemaT], max_tokens: int, usage: Usage
    ) -> SchemaT:
        def send() -> openai.types.chat.ParsedChatCompletion[SchemaT]:
            with translate_errors(openai, KEY):
                return self._client.chat.completions.parse(
                    model=self.model,
                    messages=self._messages(system, messages),
                    max_completion_tokens=max_tokens,
                    response_format=schema,
                )

        try:
            response = with_retry(send)
        except (openai.LengthFinishReasonError, ValidationError) as exc:
            raise InvalidOutputError() from exc
        except openai.ContentFilterFinishReasonError as exc:
            raise ProviderError(DECLINED, retryable=False) from exc
        if response.usage:
            usage.input_tokens = response.usage.prompt_tokens
            usage.output_tokens = response.usage.completion_tokens
        parsed = response.choices[0].message.parsed
        if parsed is None:
            raise ProviderError(DECLINED, retryable=False)
        return parsed


class OpenAIEmbeddings:
    name = "openai"

    def __init__(self, model: str):
        self.model = model
        self._client = _client()

    def embed(self, texts: list[str], usage: Usage) -> list[list[float]]:
        def send() -> openai.types.CreateEmbeddingResponse:
            with translate_errors(openai, KEY):
                return self._client.embeddings.create(model=self.model, input=texts, dimensions=EMBEDDING_DIM)

        response = with_retry(send)
        usage.input_tokens = response.usage.prompt_tokens
        return [item.embedding for item in response.data]
