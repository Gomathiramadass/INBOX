"""AI provider factory."""
from __future__ import annotations

import os
from .base import AIProvider
from .mock import MockProvider
from .ollama import OllamaProvider
from .anthropic import AnthropicProvider
from .gemini import GeminiProvider

_PROVIDER: AIProvider | None = None


def get_provider() -> AIProvider:
    """Return the configured AI provider (singleton)."""
    global _PROVIDER
    if _PROVIDER is not None:
        return _PROVIDER

    provider_name = os.environ.get("AI_PROVIDER", "mock")

    if provider_name == "ollama":
        _PROVIDER = OllamaProvider(
            os.environ.get("OLLAMA_URL", "http://localhost:11434"),
            os.environ.get("OLLAMA_MODEL", ""),
        )
    elif provider_name == "anthropic":
        _PROVIDER = AnthropicProvider(os.environ.get("ANTHROPIC_API_KEY", ""))
    elif provider_name == "gemini":
        _PROVIDER = GeminiProvider(
            os.environ.get("GEMINI_API_KEY", ""),
            os.environ.get("GEMINI_MODEL", "gemini-flash-latest"),
        )
    else:
        _PROVIDER = MockProvider()

    return _PROVIDER


__all__ = [
    "AIProvider",
    "MockProvider",
    "OllamaProvider",
    "AnthropicProvider",
    "GeminiProvider",
    "get_provider",
]
