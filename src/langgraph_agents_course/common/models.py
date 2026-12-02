from __future__ import annotations

import json
import os
import urllib.request
from dataclasses import dataclass
from importlib.metadata import PackageNotFoundError, version
from typing import Any, Literal

from langchain_core.language_models import BaseChatModel
from langchain_anthropic import ChatAnthropic
from langchain_ollama import ChatOllama
from langchain_openai import ChatOpenAI

from .claude_subscription import ClaudeSubscriptionChatModel


Provider = Literal["anthropic", "openai", "ollama", "claude-sub"]
ANTHROPIC_MODEL = "claude-haiku-5-5"
OPENAI_MODEL = "gpt-6-luna"
OLLAMA_MODEL = "qwen3.5:4b"
CLAUDE_SUB_MODEL = "haiku"
CLAUDE_SUB_ADAPTER = "langchain-claude-agent-sdk"


@dataclass(frozen=True)
class ModelIdentity:
    provider: str
    model: str
    digest: str | None
    adapter: str | None = None
    adapter_version: str | None = None


def choose_provider(requested: str | None = None) -> Provider:
    """Anthropic, OpenAI o Claude-sub; Ollama solo si se pide explícitamente."""
    if requested:
        if requested not in {"anthropic", "openai", "ollama", "claude-sub"}:
            raise ValueError(f"Proveedor desconocido: {requested}")
        if requested == "anthropic" and not os.getenv("ANTHROPIC_API_KEY"):
            raise RuntimeError("ANTHROPIC_API_KEY no está definida")
        if requested == "openai" and not os.getenv("OPENAI_API_KEY"):
            raise RuntimeError("OPENAI_API_KEY no está definida")
        return requested  # type: ignore[return-value]
    if os.getenv("ANTHROPIC_API_KEY"):
        return "anthropic"
    if os.getenv("OPENAI_API_KEY"):
        return "openai"
    return "claude-sub"


def create_chat_model(
    provider: Provider | None = None,
    *,
    max_tokens: int = 384,
    model: str | None = None,
    max_budget_usd: float = 0.25,
) -> BaseChatModel:
    """Crea un proveedor real; los fakes viven únicamente en ``tests``.

    ``claude-sub`` usa la autenticación ya abierta en Claude Code. El Agent SDK
    no ofrece un límite de tokens equivalente a la API, por eso ``max_tokens``
    no se traduce para esa ruta. Sí se limita la corrida a un turno.
    """
    provider = choose_provider(provider)
    if provider == "anthropic":
        return ChatAnthropic(
            model=model or ANTHROPIC_MODEL,
            max_tokens=max_tokens,
            output_config={"effort": "low"},
        )
    if provider == "openai":
        return ChatOpenAI(
            model=model or os.getenv("OPENAI_CHAT_MODEL", OPENAI_MODEL),
            max_completion_tokens=max_tokens,
            reasoning_effort="none",
        )
    if provider == "ollama":
        return ChatOllama(
            model=model or os.getenv("OLLAMA_MODEL", OLLAMA_MODEL),
            base_url=os.getenv("OLLAMA_BASE_URL", "http://localhost:11434"),
            num_predict=max_tokens,
            reasoning=False,
        )
    return ClaudeSubscriptionChatModel(
        model_name=model or os.getenv("CLAUDE_SUB_MODEL", CLAUDE_SUB_MODEL),
        max_turns=1,
        extra_options={"max_budget_usd": max_budget_usd},
        # El preflight de este adaptador busca un binario sin PATHEXT y falla
        # con los shims npm de Windows; el Agent SDK sí localiza su .exe.
        validate_cli_on_init=False,
    )


def model_identity(provider: Provider, message: Any | None = None) -> ModelIdentity:
    if provider == "anthropic":
        return ModelIdentity(provider, ANTHROPIC_MODEL, None)

    if provider == "openai":
        return ModelIdentity(
            provider, os.getenv("OPENAI_CHAT_MODEL", OPENAI_MODEL), None
        )

    if provider == "claude-sub":
        metadata = getattr(message, "response_metadata", {}) if message else {}
        reported_model = metadata.get("model_name") or os.getenv(
            "CLAUDE_SUB_MODEL", CLAUDE_SUB_MODEL
        )
        try:
            adapter_version = version(CLAUDE_SUB_ADAPTER)
        except PackageNotFoundError:
            adapter_version = "not-installed"
        adapter = CLAUDE_SUB_ADAPTER
        capability_adapter = metadata.get("adapter")
        if capability_adapter:
            adapter = f"{adapter}+{capability_adapter}"
        return ModelIdentity(
            provider,
            str(reported_model),
            None,
            adapter,
            adapter_version,
        )

    model = os.getenv("OLLAMA_MODEL", OLLAMA_MODEL)
    base_url = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434")
    try:
        with urllib.request.urlopen(f"{base_url}/api/tags", timeout=5) as response:
            payload = json.load(response)
        found = next(item for item in payload["models"] if item["name"] == model)
        digest = found.get("digest")
    except (OSError, KeyError, StopIteration, json.JSONDecodeError) as exc:
        raise RuntimeError(f"Ollama no reportó el modelo {model}: {exc}") from exc
    return ModelIdentity(provider, model, digest)


def usage_from_message(message: Any) -> dict[str, int]:
    raw = getattr(message, "usage_metadata", None) or {}
    return {
        "input_tokens": int(raw.get("input_tokens", 0) or 0),
        "output_tokens": int(raw.get("output_tokens", 0) or 0),
        "total_tokens": int(raw.get("total_tokens", 0) or 0),
    }

