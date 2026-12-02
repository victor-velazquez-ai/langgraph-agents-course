"""Utilidades locales de modelo y serialización para la sección 6."""

from __future__ import annotations

import json
from typing import Any

from langchain_core.messages import BaseMessage


def message_text(message: Any) -> str:
    content = getattr(message, "content", message)
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(
            block if isinstance(block, str) else str(block.get("text", ""))
            for block in content
            if isinstance(block, str) or isinstance(block, dict)
        )
    return str(content)


def json_object(message: Any) -> dict[str, Any]:
    text = message_text(message).strip()
    if text.startswith("```") and text.endswith("```"):
        text = "\n".join(text.splitlines()[1:-1]).strip()
    value = json.loads(text)
    if not isinstance(value, dict):
        raise ValueError("Se esperaba un objeto JSON")
    return value


def jsonable(value: Any) -> Any:
    """Convierte mensajes observados a datos aptos para el manifiesto."""
    if isinstance(value, BaseMessage):
        result: dict[str, Any] = {
            "type": value.type,
            "content": message_text(value),
        }
        tool_calls = getattr(value, "tool_calls", None)
        if tool_calls:
            result["tool_calls"] = tool_calls
        tool_call_id = getattr(value, "tool_call_id", None)
        if tool_call_id:
            result["tool_call_id"] = tool_call_id
        return result
    if isinstance(value, dict):
        return {str(key): jsonable(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [jsonable(item) for item in value]
    return value
