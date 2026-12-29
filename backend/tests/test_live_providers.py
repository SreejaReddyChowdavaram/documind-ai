"""Calls real AI services. Skipped unless asked for, because it needs credentials and may cost money.

    LIVE_PROVIDERS=ollama pytest tests/test_live_providers.py -v
    LIVE_PROVIDERS=anthropic,openai LIVE_OPENAI_MODEL=<model> pytest tests/test_live_providers.py -v

Keys are read from .env like the application does. One run is about ten short requests per provider.
"""

import os

import pytest
from pydantic import BaseModel

from app.core.config import EMBEDDING_DIM, Settings, get_settings
from app.core.errors import ProviderError
from app.providers.anthropic_llm import AnthropicLLM
from app.providers.base import Usage
from app.providers.ollama import OllamaEmbeddings, OllamaLLM
from app.providers.openai_compatible import OpenAIEmbeddings, OpenAILLM

ASKED = {name for name in os.environ.get("LIVE_PROVIDERS", "").split(",") if name}
MODELS = {
    "ollama": os.environ.get("LIVE_OLLAMA_MODEL", Settings.model_fields["llm_model"].default),
    "anthropic": os.environ.get("LIVE_ANTHROPIC_MODEL", "claude-opus-5-6"),
    "openai": os.environ.get("LIVE_OPENAI_MODEL", ""),
}
CLASSES = {"ollama": OllamaLLM, "anthropic": AnthropicLLM, "openai": OpenAILLM}
KEYS = {"anthropic": "anthropic_api_key", "openai": "openai_api_key"}


def ask(text: str) -> list:
    return [{"role": "user", "content": text}]


@pytest.fixture(params=list(CLASSES))
def provider(request: pytest.FixtureRequest) -> str:
    if request.param not in ASKED:
        pytest.skip(f"add {request.param} to LIVE_PROVIDERS to call it")
    if key := KEYS.get(request.param):
        # Asked for but impossible is a failure, not a skip, so a missing key cannot look like a pass.
        assert getattr(get_settings(), key), f"{key.upper()} is not set"
    assert MODELS[request.param], f"set LIVE_{request.param.upper()}_MODEL"
    return request.param


class Capital(BaseModel):
    country: str
    capital: str


def test_streams_text_and_reports_usage(provider: str):
    usage = Usage()
    pieces = list(
        CLASSES[provider](MODELS[provider]).stream(
            "Answer in one short sentence.", ask("What is the capital of France?"), 100, usage
        )
    )
    assert "Paris" in "".join(pieces)
    assert usage.input_tokens > 0 and usage.output_tokens > 0


def test_returns_validated_json(provider: str):
    usage = Usage()
    result = CLASSES[provider](MODELS[provider]).generate_json(
        "Fill in the fields.", ask("The capital of Japan"), Capital, 200, usage
    )
    assert "Tokyo" in result.capital and usage.output_tokens > 0


def test_an_unknown_model_is_explained(provider: str):
    with pytest.raises(ProviderError) as caught:
        list(CLASSES[provider]("no-such-model-exists").stream("s", ask("Hi"), 10, Usage()))
    assert not caught.value.retryable


@pytest.mark.parametrize("name", list(KEYS))
def test_a_wrong_key_is_explained(name: str, settings):
    """Reaches the real service without needing a real key."""
    if name not in ASKED:
        pytest.skip(f"add {name} to LIVE_PROVIDERS to call it")
    settings(**{KEYS[name]: "sk-invalid-key-for-a-test"})
    with pytest.raises(ProviderError, match="rejected its credentials"):
        list(CLASSES[name](MODELS[name] or "any").stream("s", ask("Hi"), 10, Usage()))


@pytest.mark.parametrize(
    ("name", "model", "maker"),
    [("ollama", "bge-m3", OllamaEmbeddings), ("openai", "text-embedding-3-large", OpenAIEmbeddings)],
)
def test_embeddings_have_the_right_size_and_meaning(name: str, model: str, maker: type):
    if name not in ASKED:
        pytest.skip(f"add {name} to LIVE_PROVIDERS to call it")
    cat, kitten, tax = maker(model).embed(["a cat", "a kitten", "income tax return"], Usage())
    dot = lambda a, b: sum(x * y for x, y in zip(a, b, strict=True))  # noqa: E731
    assert len(cat) == EMBEDDING_DIM and dot(cat, kitten) > dot(cat, tax)
