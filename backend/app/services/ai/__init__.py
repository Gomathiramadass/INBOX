"""AI provider factory."""
from __future__ import annotations

import os
from .base import AIProvider
from .mock import MockProvider
from .ollama import OllamaProvider
from .anthropic import AnthropicProvider
from .gemini import GeminiProvider

_PROVIDER: AIProvider | None = None
_PROVIDER_KEY: tuple | None = None


def reset_provider() -> None:
    """Forget the cached provider (tests and config changes)."""
    global _PROVIDER, _PROVIDER_KEY
    _PROVIDER = None
    _PROVIDER_KEY = None


def _setting(name: str, default: str = "") -> str:
    """Prefer the Flask config (so tests can force mock), else the env."""
    try:
        from flask import current_app, has_app_context

        if has_app_context():
            value = current_app.config.get(name)
            if value not in (None, ""):
                return str(value)
    except Exception:
        pass
    return os.environ.get(name, default)


def get_provider() -> AIProvider:
    """Return the configured AI provider (singleton)."""
    global _PROVIDER, _PROVIDER_KEY

    provider_name = _setting("AI_PROVIDER", "mock").strip().lower()
    model = _setting("GEMINI_MODEL", "gemini-flash-latest")
    draft_model = _setting("GEMINI_DRAFT_MODEL", model)
    key = (provider_name, model, draft_model)
    if _PROVIDER is not None and _PROVIDER_KEY == key:
        return _PROVIDER

    if provider_name == "ollama":
        _PROVIDER = OllamaProvider(
            _setting("OLLAMA_URL", "http://localhost:11434"),
            _setting("OLLAMA_MODEL", ""),
        )
    elif provider_name == "anthropic":
        _PROVIDER = AnthropicProvider(_setting("ANTHROPIC_API_KEY", ""))
    elif provider_name == "gemini":
        _PROVIDER = GeminiProvider(
            _setting("GEMINI_API_KEY", ""),
            model,
            draft_model=draft_model,
        )
    else:
        _PROVIDER = MockProvider()

    _PROVIDER_KEY = key
    return _PROVIDER


__all__ = [
    "AIProvider",
    "MockProvider",
    "OllamaProvider",
    "AnthropicProvider",
    "GeminiProvider",
    "get_provider",
    "reset_provider",
]
