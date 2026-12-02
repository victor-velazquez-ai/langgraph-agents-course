"""lg-2-3: un bucle ReAct visible con ``ToolNode`` y ``tools_condition``."""

from __future__ import annotations

import json
import time
from collections.abc import Callable
from typing import Any

from langchain.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
from langchain.tools import tool
from langchain_core.messages import AnyMessage
from langgraph.graph import END, START, MessagesState, StateGraph
from langgraph.prebuilt import ToolNode, tools_condition

from ..common.capture import save_capture
from ..common.cli import parser_for, resolve_provider
from ..common.costs import CostLedger
from ..common.data import by_id
from ..common.models import (
    ModelIdentity,
    Provider,
    create_chat_model,
    model_identity,
)
from ._output import frozen_command, terminal_outputs


LESSON = "lg-2-3"
MODULE = "langgraph_agents_course.s02_core.lg_2_3"

SYSTEM_PROMPT = """Eres analista del escritorio de excepciones de Meridian Logistics.
Todos los datos son ficticios. Consulta las tools antes de recomendar. Explica
el estado del envío y la factura, pero no prometas ni ejecutes un reembolso:
USD 1,850 requiere aprobación humana."""

USER_PROMPT = """Analiza el expediente MX-2048. Usa consultar_tracking con
SHP-2048 y consultar_factura con INV-7781. Después redacta una recomendación
breve y verificable para operaciones."""


@tool
def consultar_tracking(shipment_id: str) -> str:
    """Consulta el tracking sintético de un envío por ``shipment_id``."""
    shipment = by_id("shipments.json", "shipment_id", shipment_id)
    fields = {
        "shipment_id": shipment["shipment_id"],
        "status": shipment["status"],
        "delay_hours": shipment["delay_hours"],
        "sla_hours": shipment["sla_hours"],
        "last_scan": shipment["last_scan"],
    }
    return json.dumps(fields, ensure_ascii=False)


@tool
def consultar_factura(invoice_id: str) -> str:
    """Consulta una factura sintética por ``invoice_id``."""
    invoice = by_id("invoices.json", "invoice_id", invoice_id)
    fields = {
        "invoice_id": invoice["invoice_id"],
        "shipment_id": invoice["shipment_id"],
        "status": invoice["status"],
        "refund_requested_usd": invoice["refund_requested_usd"],
    }
    return json.dumps(fields, ensure_ascii=False)


TOOLS = [consultar_tracking, consultar_factura]


def build_graph(call_model: Callable[[list[AnyMessage]], AIMessage]):
    """Permite inyectar un modelo real o un fake únicamente desde tests."""

    def agent(state: MessagesState) -> dict:
        return {"messages": [call_model(state["messages"])]}

    builder = StateGraph(MessagesState)
    builder.add_node("agent", agent)
    builder.add_node("tools", ToolNode(TOOLS))
    builder.add_edge(START, "agent")
    builder.add_conditional_edges(
        "agent", tools_condition, {"tools": "tools", END: END}
    )
    builder.add_edge("tools", "agent")
    return builder.compile()


def _content_text(message: AnyMessage) -> str:
    if isinstance(message.content, str):
        return message.content
    text: list[str] = []
    for block in message.content:
        if isinstance(block, str):
            text.append(block)
        elif isinstance(block, dict) and isinstance(block.get("text"), str):
            text.append(block["text"])
        else:
            text.append(str(block))
    return " ".join(text).strip()


def serialize_message(message: AnyMessage) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "role": message.type,
        "content": _content_text(message),
    }
    if isinstance(message, AIMessage):
        payload["tool_calls"] = message.tool_calls
    if isinstance(message, ToolMessage):
        payload.update(
            {"tool_name": message.name, "tool_call_id": message.tool_call_id}
        )
    return payload


def transcript_events(messages: list[AnyMessage]) -> list[dict[str, Any]]:
    events: list[dict[str, Any]] = []
    for message in messages:
        payload = serialize_message(message)
        if isinstance(message, ToolMessage):
            kind = "tool_result"
        elif isinstance(message, AIMessage):
            kind = "model_tool_call" if message.tool_calls else "model_response"
        else:
            kind = "input_message"
        events.append({"sequence": len(events) + 1, "type": kind, **payload})
    return events


def run_demo(
    provider: Provider, max_cost_usd: float
) -> tuple[dict, list[dict], dict, ModelIdentity]:
    ledger = CostLedger(provider=provider, max_cost_usd=max_cost_usd)
    model = create_chat_model(
        provider, max_tokens=384, max_budget_usd=max_cost_usd
    ).bind_tools(TOOLS)
    model_messages: list[AIMessage] = []

    def call_model(messages: list[AnyMessage]) -> AIMessage:
        prompt_for_budget = "\n".join(_content_text(message) for message in messages)
        ledger.before_call(prompt_for_budget, max_output_tokens=384)
        response = model.invoke(messages)
        if not isinstance(response, AIMessage):
            raise TypeError(f"Se esperaba AIMessage, llegó {type(response).__name__}")
        model_messages.append(response)
        ledger.record(response, label=f"react_turn_{len(model_messages)}")
        return response

    initial_messages: list[AnyMessage] = [
        SystemMessage(SYSTEM_PROMPT),
        HumanMessage(USER_PROMPT),
    ]
    final = build_graph(call_model).invoke(
        {"messages": initial_messages}, {"recursion_limit": 10}
    )
    messages = final["messages"]
    ai_messages = [message for message in messages if isinstance(message, AIMessage)]
    tool_messages = [
        message for message in messages if isinstance(message, ToolMessage)
    ]
    calls = [call for message in ai_messages for call in message.tool_calls]
    called_names = [call["name"] for call in calls]
    final_answer = _content_text(ai_messages[-1]) if ai_messages else ""
    verification_passed = (
        {"consultar_tracking", "consultar_factura"}.issubset(called_names)
        and bool(tool_messages)
        and bool(final_answer)
        and not ai_messages[-1].tool_calls
    )
    identity = model_identity(provider, model_messages[-1] if model_messages else None)
    events = transcript_events(messages)
    result = {
        "case_id": "MX-2048",
        "messages": [serialize_message(message) for message in messages],
        "tool_calls": calls,
        "tool_results": [serialize_message(message) for message in tool_messages],
        "recommendation": final_answer,
        "verification": {
            "required_tools": ["consultar_tracking", "consultar_factura"],
            "called_tools": called_names,
            "final_answer_after_tools": bool(final_answer)
            and not ai_messages[-1].tool_calls,
            "passed": verification_passed,
        },
        "key_values": {
            "model_calls": len(model_messages),
            "tool_calls": len(calls),
            "tools_used": called_names,
            "refund_requires_human_approval": True,
            "verification_passed": verification_passed,
        },
    }
    return result, events, ledger.as_dict(), identity


def main() -> None:
    parser = parser_for(LESSON, uses_model=True)
    args = parser.parse_args()
    resolve_provider(args)
    started = time.perf_counter()
    result, events, cost, identity = run_demo(args.provider, args.max_cost_usd)
    stdout, ansi = terminal_outputs(LESSON, result)
    save_capture(
        capture_dir=args.capture_dir,
        lesson=LESSON,
        command=frozen_command(MODULE, args),
        result=result,
        events=events,
        identity=identity,
        cost=cost,
        started_at=started,
        data_files=("shipments.json", "invoices.json"),
        stdout_text=stdout,
        ansi_text=ansi,
        extra_metadata={
            "claude_sub_metrics_warning": (
                "Tokens, cache, costo y latencia son del harness de Claude Code; "
                "no deben narrarse como métricas de API."
                if args.provider == "claude-sub"
                else None
            )
        },
    )


if __name__ == "__main__":
    main()
