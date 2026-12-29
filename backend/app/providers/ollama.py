"""Local models through Ollama's native API.

The native API is used instead of the OpenAI-compatible one because only it accepts `num_ctx`.
Without that, Ollama silently cuts long prompts at its default context size.
"""

import json
import logging
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

import httpx
from pydantic import ValidationError

from app.core.config import get_settings
from app.core.errors import InvalidOutputError, ProviderError
from app.providers.base import ChatMessage, SchemaT, Usage
from app.providers.http import with_retry

logger = logging.getLogger(__name__)


class _Ollama:
    """Holds one HTTP client for the life of the provider. Building one loads the TLS store, which is slow."""

    name = "ollama"

    def __init__(self, model: str):
        settings = get_settings()
        self.model = model
        self._client = httpx.Client(
            base_url=settings.ollama_base_url,
            timeout=httpx.Timeout(settings.ai_timeout_seconds, connect=settings.ai_connect_timeout_seconds),
        )

    def _post(self, path: str, payload: dict[str, Any]) -> dict[str, Any]:
        def send() -> dict[str, Any]:
            with _translate_errors(self.model):
                return self._client.post(path, json=payload).raise_for_status().json()

        return with_retry(send)


@contextmanager
def _translate_errors(model: str) -> Iterator[None]:
    try:
        yield
    except httpx.HTTPStatusError as exc:
        status = exc.response.status_code
        logger.warning("Ollama returned %s for model %s", status, model)
        if status == 404:
            raise ProviderError(
                f"The AI model '{model}' is not installed. Run: ollama pull {model}", retryable=False
            ) from exc
        raise ProviderError(
            "The AI model could not complete the request. Try again.", retryable=status >= 500
        ) from exc
    except httpx.TimeoutException as exc:
        raise ProviderError(
            "The AI model took too long to respond. Try again.",
            timed_out=not isinstance(exc, httpx.ConnectTimeout),
        ) from exc
    except (httpx.HTTPError, json.JSONDecodeError) as exc:
        raise ProviderError("Cannot reach the local AI service. Check that Ollama is running.") from exc


class OllamaLLM(_Ollama):
    def _payload(
        self, system: str, messages: list[ChatMessage], max_tokens: int, **extra: Any
    ) -> dict[str, Any]:
        return {
            "model": self.model,
            "messages": [{"role": "system", "content": system}, *messages],
            # Hidden reasoning multiplies latency on small local models without helping grounded answers.
            "think": False,
            "options": {
                "temperature": 0.2,
                "num_ctx": get_settings().ollama_context_tokens,
                "num_predict": max_tokens,
            },
            "keep_alive": "15m",
            **extra,
        }

    def stream(
        self, system: str, messages: list[ChatMessage], max_tokens: int, usage: Usage
    ) -> Iterator[str]:
        payload = self._payload(system, messages, max_tokens, stream=True)
        request = self._client.build_request("POST", "/api/chat", json=payload)

        def open_stream() -> httpx.Response:
            with _translate_errors(self.model):
                response = self._client.send(request, stream=True)
                if response.is_error:
                    response.read()
                    response.raise_for_status()
                return response

        # Only opening is retried. Once text has been shown, starting over would repeat it.
        response = with_retry(open_stream)
        finished = False
        try:
            with _translate_errors(self.model):
                for line in response.iter_lines():
                    if not line:
                        continue
                    event = json.loads(line)
                    if event.get("error"):
                        raise ProviderError("The AI model stopped unexpectedly. Try again.")
                    if text := event.get("message", {}).get("content"):
                        yield text
                    if event.get("done"):
                        finished = True
                        usage.input_tokens = event.get("prompt_eval_count", 0)
                        usage.output_tokens = event.get("eval_count", 0)
        finally:
            response.close()
        if not finished:
            raise ProviderError("The AI model stopped before finishing. Try again.")

    def generate_json(
        self, system: str, messages: list[ChatMessage], schema: type[SchemaT], max_tokens: int, usage: Usage
    ) -> SchemaT:
        payload = self._payload(system, messages, max_tokens, stream=False, format=schema.model_json_schema())
        body = self._post("/api/chat", payload)
        usage.input_tokens = body.get("prompt_eval_count", 0)
        usage.output_tokens = body.get("eval_count", 0)
        try:
            return schema.model_validate_json(body["message"]["content"])
        except ValidationError as exc:
            raise InvalidOutputError() from exc


class OllamaEmbeddings(_Ollama):
    def embed(self, texts: list[str], usage: Usage) -> list[list[float]]:
        payload = {"model": self.model, "input": texts, "keep_alive": "15m"}
        body = self._post("/api/embed", payload)
        usage.input_tokens = body.get("prompt_eval_count", 0)
        return body["embeddings"]
