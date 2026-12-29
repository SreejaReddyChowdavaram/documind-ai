"""Provider contracts. Services depend on these, never on a vendor SDK."""

from collections.abc import Iterator
from dataclasses import dataclass
from typing import Literal, Protocol, TypedDict, TypeVar

from pydantic import BaseModel

SchemaT = TypeVar("SchemaT", bound=BaseModel)


class ChatMessage(TypedDict):
    role: Literal["user", "assistant"]
    content: str


@dataclass
class Usage:
    input_tokens: int = 0
    output_tokens: int = 0


class LLMProvider(Protocol):
    name: str
    model: str

    def stream(
        self, system: str, messages: list[ChatMessage], max_tokens: int, usage: Usage
    ) -> Iterator[str]:
        """Yield text as it is generated and fill in `usage` before finishing."""
        ...

    def generate_json(
        self, system: str, messages: list[ChatMessage], schema: type[SchemaT], max_tokens: int, usage: Usage
    ) -> SchemaT:
        """Return output validated against `schema`."""
        ...


class EmbeddingProvider(Protocol):
    name: str
    model: str

    def embed(self, texts: list[str], usage: Usage) -> list[list[float]]: ...


class OCRProvider(Protocol):
    name: str

    def read(self, image: bytes) -> str: ...


class Reranker(Protocol):
    name: str

    def score(self, query: str, passages: list[str]) -> list[float]: ...
