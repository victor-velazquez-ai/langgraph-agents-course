"""Utilidades locales para respuestas JSON de los patrones de la sección 5."""

from __future__ import annotations

import json
from typing import Any

from langchain_core.language_models import BaseChatModel

from ..common.costs import CostLedger


def message_text(message: Any) -> str:
    """Normaliza contenido textual sin inventar una respuesta del modelo."""
    content = getattr(message, "content", message)
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for block in content:
            if isinstance(block, str):
                parts.append(block)
            elif isinstance(block, dict) and isinstance(block.get("text"), str):
                parts.append(block["text"])
        return "\n".join(parts)
    return str(content)


def json_object(message: Any) -> dict[str, Any]:
    """Decodifica JSON estricto; solo tolera un fence de Markdown completo."""
    text = message_text(message).strip()
    if text.startswith("```") and text.endswith("```"):
        lines = text.splitlines()
        text = "\n".join(lines[1:-1]).strip()
    payload = json.loads(text)
    if not isinstance(payload, dict):
        raise ValueError("El modelo debe devolver un objeto JSON")
    return payload


def call_json(
    model: BaseChatModel,
    ledger: CostLedger,
    prompt: str,
    *,
    label: str,
    max_output_tokens: int = 384,
) -> tuple[dict[str, Any], Any]:
    ledger.before_call(prompt, max_output_tokens=max_output_tokens)
    message = model.invoke(prompt)
    ledger.record(message, label=label)
    return json_object(message), message
