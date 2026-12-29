"""Builds the configured providers. Instances are cached because clients and models are reusable."""

import logging
from functools import lru_cache

from app.core.config import get_settings
from app.providers.base import EmbeddingProvider, LLMProvider, OCRProvider, Reranker

logger = logging.getLogger(__name__)


@lru_cache
def get_llm() -> LLMProvider:
    settings = get_settings()
    match settings.llm_provider:
        case "ollama":
            from app.providers.ollama import OllamaLLM

            return OllamaLLM(settings.llm_model)
        case "anthropic":
            from app.providers.anthropic_llm import AnthropicLLM

            return AnthropicLLM(settings.llm_model)
        case "openai":
            from app.providers.openai_compatible import OpenAILLM

            return OpenAILLM(settings.llm_model)
        case "mock":
            from app.providers.mock import MockLLM

            return MockLLM()


@lru_cache
def get_embedder() -> EmbeddingProvider:
    settings = get_settings()
    match settings.embedding_provider:
        case "ollama":
            from app.providers.ollama import OllamaEmbeddings

            return OllamaEmbeddings(settings.embedding_model)
        case "openai":
            from app.providers.openai_compatible import OpenAIEmbeddings

            return OpenAIEmbeddings(settings.embedding_model)
        case "mock":
            from app.providers.mock import MockEmbeddings

            return MockEmbeddings()


@lru_cache
def get_ocr() -> OCRProvider | None:
    if get_settings().ocr_provider == "none":
        return None
    from app.providers.local import RapidOCR

    return RapidOCR()


@lru_cache
def get_reranker() -> Reranker | None:
    """Reranking improves results but search works without it, so a failed load only disables it."""
    if get_settings().rerank_provider == "none":
        return None
    from app.providers.local import CrossEncoderReranker

    try:
        return CrossEncoderReranker()
    except Exception:
        logger.exception("Reranker could not be loaded; continuing with fused search ranking")
        return None
