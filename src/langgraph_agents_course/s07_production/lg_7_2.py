"""lg-7-2: grafo capstone exportable a Agent Server y captura de traza."""

from __future__ import annotations

import os
import time
from typing import Any, TypedDict

from langchain_core.language_models import BaseChatModel
from langchain_core.tracers.context import collect_runs
from langgraph.graph import END, START, StateGraph

from langgraph_agents_course.common.capture import cli_command, save_capture
from langgraph_agents_course.common.cli import parser_for, resolve_provider
from langgraph_agents_course.common.costs import CostLedger
from langgraph_agents_course.common.data import by_id
from langgraph_agents_course.common.models import (
    Provider,
    choose_provider,
    create_chat_model,
    model_identity,
    usage_from_message,
)
from langgraph_agents_course.s06_multi_agent._model_io import json_object


LESSON = "lg-7-2"
MODULE = "langgraph_agents_course.s07_production.lg_7_2"


class CapstoneState(TypedDict, total=False):
    case_id: str
    shipment: dict[str, Any]
    invoice: dict[str, Any]
    analysis: dict[str, Any]
    approval_required: bool
    status: str
    model_usage: dict[str, int]


def build_graph(
    model: BaseChatModel,
    ledger: CostLedger,
    message_sink: list[Any] | None = None,
):
    def load_context(state: CapstoneState) -> dict[str, Any]:
        shipment = by_id("shipments.json", "case_id", state["case_id"])
        invoice = by_id("invoices.json", "shipment_id", shipment["shipment_id"])
        return {"shipment": shipment, "invoice": invoice, "status": "context_loaded"}

    def analyze(state: CapstoneState) -> dict[str, Any]:
        facts = {
            "case_id": state["case_id"],
            "delay_hours": state["shipment"]["delay_hours"],
            "sla_hours": state["shipment"]["sla_hours"],
            "refund_requested_usd": state["invoice"]["refund_requested_usd"],
        }
        prompt = f"""Analiza el capstone ficticio de Meridian: {facts}.
Devuelve solo JSON con priority, recommendation y customer_message.
No afirmes que el reembolso fue aprobado o ejecutado."""
        ledger.before_call(prompt, max_output_tokens=300)
        message = model.invoke(prompt)
        ledger.record(message, label="capstone:analysis")
        if message_sink is not None:
            message_sink.append(message)
        analysis = json_object(message)
        required = ("priority", "recommendation", "customer_message")
        if any(not isinstance(analysis.get(key), str) for key in required):
            raise ValueError(f"El análisis debe incluir {required}")
        return {"analysis": analysis, "model_usage": usage_from_message(message)}

    def policy(state: CapstoneState) -> dict[str, Any]:
        approval = state["invoice"]["refund_requested_usd"] > 0
        return {
            "approval_required": approval,
            "status": "pending_human_approval" if approval else "ready_to_close",
        }

    builder = StateGraph(CapstoneState)
    builder.add_node("load_context", load_context)
    builder.add_node("analyze", analyze)
    builder.add_node("policy", policy)
    builder.add_edge(START, "load_context")
    builder.add_edge("load_context", "analyze")
    builder.add_edge("analyze", "policy")
    builder.add_edge("policy", END)
    return builder.compile()


def run_demo(
    model: BaseChatModel, ledger: CostLedger
) -> tuple[dict[str, Any], list[dict[str, Any]], Any]:
    messages: list[Any] = []
    capstone = build_graph(model, ledger, messages)
    events: list[dict[str, Any]] = []
    final: CapstoneState = {}
    with collect_runs() as collector:
        for part in capstone.stream(
            {"case_id": "MX-2048"},
            stream_mode=["updates", "values"],
            version="v2",
            config={"run_name": "lg-7-2-capstone", "tags": ["course-capture"]},
        ):
            events.append({
                "sequence": len(events) + 1,
                "type": part["type"],
                "namespace": list(part["ns"]),
                "data": part["data"],
            })
            if part["type"] == "values":
                final = part["data"]
    trace_ids = [str(run.id) for run in collector.traced_runs]
    tracing_requested = os.getenv("LANGSMITH_TRACING", "").lower() in {
        "1", "true", "yes"
    }
    tracing_authenticated = bool(os.getenv("LANGSMITH_API_KEY"))
    result = {
        "case_id": final["case_id"],
        "final_state": final,
        "agent_server": {
            "command": "uv run --frozen langgraph dev --no-browser",
            "graph_name": "meridian",
            "purpose": "desarrollo local; no es despliegue productivo",
        },
        "trace": {
            "run_ids": trace_ids,
            "local_trace_captured": bool(trace_ids),
            "langsmith_upload_requested": tracing_requested,
            "langsmith_authenticated": tracing_authenticated,
            "langsmith_upload_claimed": tracing_requested and tracing_authenticated,
        },
        "delivery_checks": {
            "state_visible": True,
            "approval_gate_visible": final["approval_required"],
            "tests_required": True,
            "capture_required": True,
        },
        "key_values": {
            "status": final["status"],
            "approval_required": final["approval_required"],
            "trace_run_count": len(trace_ids),
            "langgraph_dev_is_production": False,
            "model_calls": len(ledger.calls),
        },
    }
    return result, events, messages[-1]


def _server_provider() -> Provider:
    requested = os.getenv("MERIDIAN_PROVIDER")
    return choose_provider(requested)


# Entrada que consume langgraph.json. El ledger conserva el límite dentro del
# proceso de desarrollo; las capturas CLI crean uno nuevo por ejecución.
_provider = _server_provider()
_server_ledger = CostLedger(_provider, 0.25)
graph = build_graph(
    create_chat_model(_provider, max_tokens=320, max_budget_usd=0.25),
    _server_ledger,
)


def main() -> None:
    args = parser_for(LESSON, uses_model=True).parse_args()
    resolve_provider(args)
    started = time.perf_counter()
    ledger = CostLedger(args.provider, args.max_cost_usd)
    model = create_chat_model(args.provider, max_tokens=320, max_budget_usd=args.max_cost_usd)
    result, events, last_message = run_demo(model, ledger)
    save_capture(
        capture_dir=args.capture_dir,
        lesson=LESSON,
        command=cli_command(MODULE, args),
        result=result,
        events=events,
        identity=model_identity(args.provider, last_message),
        cost=ledger.as_dict(),
        started_at=started,
        data_files=("shipments.json", "invoices.json"),
        extra_metadata={
            "claude_sub_metrics_narratable": args.provider != "claude-sub",
            "studio_capture_note": (
                "El run es real; una toma de Studio requiere abrir la URL local "
                "que imprime langgraph dev."
            ),
        },
    )


if __name__ == "__main__":
    main()
