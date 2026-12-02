from __future__ import annotations

import json
import os
import shutil
import subprocess
import uuid
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

from langchain_claude_agent_sdk import ChatClaudeAgent
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langchain_core.runnables import Runnable
from langchain_core.tools import BaseTool
from langchain_core.utils.function_calling import convert_to_openai_tool
from pydantic import BaseModel, Field


def _cli_command() -> list[str]:
    """Usa node.exe directamente; evita el shim .cmd inseguro en Windows."""
    if os.name == "nt":
        appdata = os.getenv("APPDATA")
        native_cli = (
            Path(appdata)
            / "npm"
            / "node_modules"
            / "@anthropic-ai"
            / "claude-code"
            / "bin"
            / "claude.exe"
            if appdata
            else Path()
        )
        if native_cli.is_file():
            return [str(native_cli)]
    executable = shutil.which("claude")
    if executable:
        return [executable]
    raise RuntimeError("Claude Code no está instalado o no está en PATH")


def _message_text(message: BaseMessage) -> str:
    if isinstance(message.content, str):
        return message.content
    return json.dumps(message.content, ensure_ascii=False)


def _transcript(messages: list[BaseMessage]) -> str:
    lines: list[str] = []
    for message in messages:
        if isinstance(message, ToolMessage):
            role = f"tool_result({message.tool_call_id})"
        else:
            role = message.type
        lines.append(f"{role}: {_message_text(message)}")
        if isinstance(message, AIMessage) and message.tool_calls:
            lines.append(
                "assistant_tool_calls: "
                + json.dumps(message.tool_calls, ensure_ascii=False)
            )
    return "\n".join(lines)


def _usage(payload: dict[str, Any]) -> dict[str, int]:
    raw = payload.get("usage") or {}
    input_tokens = sum(
        int(raw.get(key, 0) or 0)
        for key in (
            "input_tokens",
            "cache_creation_input_tokens",
            "cache_read_input_tokens",
        )
    )
    output_tokens = int(raw.get("output_tokens", 0) or 0)
    return {
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "total_tokens": input_tokens + output_tokens,
    }


class ClaudeCliToolModel(BaseChatModel):
    """Fallback honesto: solo emula ``bind_tools`` mediante JSON de CLI.

    Claude Code corre sin tools internos. El modelo propone exactamente una
    llamada y LangGraph/ToolNode es el único responsable de ejecutarla.
    """

    model_name: str = "haiku"
    max_budget_usd: float = 0.25
    tool_schemas: list[dict[str, Any]] = Field(default_factory=list)
    tool_choice: str | dict[str, Any] | None = None

    @property
    def _llm_type(self) -> str:
        return "claude-code-cli-tool-proposal"

    @property
    def _identifying_params(self) -> dict[str, Any]:
        return {
            "model": self.model_name,
            "adapter": "minimal-claude-cli-bind-tools",
        }

    def bind_tools(
        self,
        tools: Sequence[dict[str, Any] | type | Callable[..., Any] | BaseTool],
        *,
        tool_choice: str | dict[str, Any] | None = None,
        **kwargs: Any,
    ) -> Runnable:
        if kwargs:
            raise ValueError(f"Argumentos de bind_tools no soportados: {kwargs}")
        schemas = [convert_to_openai_tool(tool) for tool in tools]
        return self.model_copy(
            update={"tool_schemas": schemas, "tool_choice": tool_choice}
        )

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: Any | None = None,
        **kwargs: Any,
    ) -> ChatResult:
        del stop, run_manager, kwargs
        names = [schema["function"]["name"] for schema in self.tool_schemas]
        response_schema = {
            "type": "object",
            "properties": {
                "type": {"type": "string", "enum": ["tool_call", "final"]},
                "name": {"type": "string", "enum": names or ["none"]},
                "args": {"type": "object"},
                "content": {"type": "string"},
            },
            "required": ["type"],
            "additionalProperties": False,
        }
        contract = (
            "Actúas como chat model dentro de LangGraph. No ejecutes tools. "
            "Si necesitas una, devuelve type=tool_call, su name y args. "
            "Si ya tienes un tool_result o puedes responder, devuelve type=final "
            "y content. Solo una llamada por respuesta. Tools disponibles: "
            + json.dumps(self.tool_schemas, ensure_ascii=False)
        )
        command = _cli_command() + [
            "--model",
            self.model_name,
            "--output-format",
            "json",
            "--json-schema",
            json.dumps(response_schema),
            "--tools",
            "",
            "--permission-mode",
            "plan",
            "--max-budget-usd",
            str(self.max_budget_usd),
            "--append-system-prompt",
            contract,
            "--print",
            _transcript(messages),
        ]
        completed = subprocess.run(
            command,
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=120,
        )
        if completed.returncode:
            detail = completed.stderr.strip() or completed.stdout.strip()
            raise RuntimeError(f"Claude Code falló ({completed.returncode}): {detail}")
        payload = json.loads(completed.stdout)
        structured = payload.get("structured_output")
        if not isinstance(structured, dict):
            raw_result = payload.get("result", "")
            structured = json.loads(raw_result) if raw_result else {"type": "final"}

        model_usage = payload.get("modelUsage") or payload.get("model_usage") or {}
        reported_model = next(iter(model_usage), self.model_name)
        metadata = {
            "model_name": reported_model,
            "session_id": payload.get("session_id"),
            "total_cost_usd": payload.get("total_cost_usd"),
            "duration_ms": payload.get("duration_ms"),
            "adapter": "minimal-claude-cli-bind-tools",
        }
        tool_calls: list[dict[str, Any]] = []
        content = str(structured.get("content", ""))
        if structured.get("type") == "tool_call" and structured.get("name") in names:
            content = ""
            tool_calls.append(
                {
                    "name": structured["name"],
                    "args": structured.get("args") or {},
                    "id": f"call_{uuid.uuid4().hex[:16]}",
                    "type": "tool_call",
                }
            )
        message = AIMessage(
            content=content,
            tool_calls=tool_calls,
            usage_metadata=_usage(payload),
            response_metadata=metadata,
        )
        return ChatResult(generations=[ChatGeneration(message=message)])


class ClaudeSubscriptionChatModel(ChatClaudeAgent):
    """Agent SDK para chat; fallback CLI únicamente al enlazar tools."""

    def bind_tools(
        self,
        tools: Sequence[dict[str, Any] | type | Callable[..., Any] | BaseTool],
        *,
        tool_choice: str | dict[str, Any] | None = None,
        **kwargs: Any,
    ) -> Runnable:
        budget = float(self.extra_options.get("max_budget_usd", 0.25))
        fallback = ClaudeCliToolModel(
            model_name=self.model or "haiku",
            max_budget_usd=budget,
        )
        return fallback.bind_tools(
            tools, tool_choice=tool_choice, **kwargs
        )
