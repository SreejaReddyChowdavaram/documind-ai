"""Deterministic stand-ins for tests and UI development. This is not AI.

Settings refuse these in production, and every mock answer says what it is. Embeddings hash words into
a vector, so texts sharing words really are close and retrieval tests stay meaningful.
"""

import hashlib
import math
import re
from collections.abc import Iterator
from typing import Any, get_args, get_origin

from pydantic import BaseModel

from app.core.config import EMBEDDING_DIM
from app.providers.base import ChatMessage, SchemaT, Usage

MOCK_NOTICE = "[Mock response, not AI]"
_STOPWORDS = set(
    [
        "a",
        "an",
        "and",
        "are",
        "as",
        "at",
        "be",
        "by",
        "do",
        "does",
        "for",
        "from",
        "how",
        "in",
        "is",
        "it",
        "of",
        "on",
        "or",
        "that",
        "the",
        "this",
        "to",
        "was",
        "what",
        "when",
        "where",
        "which",
        "who",
        "why",
        "with",
        "explain",
        "describe",
        "tell",
        "me",
        "about",
        "can",
        "you",
    ]
)


def _words(text: str) -> list[str]:
    return [w.rstrip("s") for w in re.findall(r"\w+", text.lower()) if w not in _STOPWORDS]


class MockEmbeddings:
    name = "mock"
    model = "mock-hash"

    def embed(self, texts: list[str], usage: Usage) -> list[list[float]]:
        usage.input_tokens = sum(len(t.split()) for t in texts)
        return [self._vector(text) for text in texts]

    @staticmethod
    def _vector(text: str) -> list[float]:
        vector = [0.0] * EMBEDDING_DIM
        for word in _words(text):
            vector[
                int(hashlib.md5(word.encode(), usedforsecurity=False).hexdigest(), 16) % EMBEDDING_DIM
            ] += 1
        norm = math.sqrt(sum(v * v for v in vector))
        if norm == 0:
            vector[0] = norm = 1.0
        return [v / norm for v in vector]


class MockLLM:
    name = "mock"
    model = "mock-extractive"

    def stream(
        self, system: str, messages: list[ChatMessage], max_tokens: int, usage: Usage
    ) -> Iterator[str]:
        prompt = messages[-1]["content"]
        _, rewriting, latest = prompt.partition("Latest message:\n")
        if rewriting:
            yield latest
            return
        answer = f"{MOCK_NOTICE} {self._extract(prompt)}"
        usage.input_tokens = len((system + prompt).split())
        usage.output_tokens = len(answer.split())
        yield from re.findall(r"\S+\s*", answer)

    @staticmethod
    def _extract(prompt: str) -> str:
        """Quote the passages that share most words with the question, with their markers."""
        passages = re.findall(r'<passage id="(\d+)"[^>]*>\n(.*?)\n</passage>', prompt, re.S)
        question = set(_words(prompt.rsplit("</passages>", 1)[-1]))
        ranked = sorted(passages, key=lambda p: -len(question & set(_words(p[1]))))
        parts = []
        for marker, text in ranked[:2]:
            sentences = re.split(r"(?<=[.!?])\s+", text.strip())
            best = max(sentences, key=lambda s: len(question & set(_words(s))))
            parts.append(f"{best.strip()} [{marker}]")
        return "\n\n".join(parts) or "No passages were provided."

    def generate_json(
        self, system: str, messages: list[ChatMessage], schema: type[SchemaT], max_tokens: int, usage: Usage
    ) -> SchemaT:
        prompt = messages[-1]["content"]
        usage.input_tokens = len((system + prompt).split())
        usage.output_tokens = 50
        passages = {
            int(m): t for m, t in re.findall(r'<passage id="(\d+)"[^>]*>\n(.*?)\n</passage>', prompt, re.S)
        }
        return schema.model_validate(_fill(schema, passages or {1: prompt}, 0))


def _fill(schema: type[BaseModel], passages: dict[int, str], index: int) -> dict[str, Any]:
    return {
        name: _value(name, field.annotation, passages, index) for name, field in schema.model_fields.items()
    }


def _value(name: str, annotation: Any, passages: dict[int, str], index: int) -> Any:
    """Fill a field from the passages, so mock study items really are supported by their source."""
    marker, text = list(passages.items())[index % len(passages)]
    if get_origin(annotation) is list:
        item = get_args(annotation)[0]
        if item is str:
            return [f"{MOCK_NOTICE} wrong option {n}" for n in range(1, 4)]
        return [_value(name, item, passages, i) for i in range(len(passages))]
    if isinstance(annotation, type) and issubclass(annotation, BaseModel):
        return _fill(annotation, passages, index)
    if annotation is bool:
        return True
    if annotation is int:
        return marker
    body = " ".join(line for line in text.split("\n") if not line.startswith("#"))
    sentence = re.split(r"(?<=[.!?])\s+", body.strip())[0][:300]
    return f"{MOCK_NOTICE} {sentence}" if name in ("question", "front") else sentence
