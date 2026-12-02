"""lg-5-1: orchestrator-worker con fan-out dinámico mediante Send."""

from __future__ import annotations

import operator
import time
from typing import Annotated, Any, TypedDict

from langchain_core.language_models import BaseChatModel
from langgraph.graph import END, START, StateGraph
from langgraph.types import Send

from ..common.capture import cli_command, save_capture
from ..common.cli import parser_for, resolve_provider
from ..common.costs import CostLedger
from ..common.data import by_id
from ..common.models import create_chat_model, model_identity
from ._model_io import call_json


LESSON = "lg-5-1"
MODULE = "langgraph_agents_course.s05_patterns.lg_5_1"
WORKER_KINDS = ("tracking", "billing", "communication")


class WorkerTask(TypedDict):
    kind: str
    objective: str


class WorkerOutput(TypedDict):
    kind: str
    finding: str
    source: str


class OrchestratorState(TypedDict, total=False):
    case_id: str
    tasks: list[WorkerTask]
    planner_raw: dict[str, Any]
    worker_outputs: Annotated[list[WorkerOutput], operator.add]
    final_report: dict[str, str]


def _validate_tasks(payload: dict[str, Any]) -> list[WorkerTask]:
    raw_tasks = payload.get("tasks")
    if not isinstance(raw_tasks, list):
        raise ValueError("El orquestador no devolvió tasks[]")
    tasks: list[WorkerTask] = []
    for item in raw_tasks:
        if not isinstance(item, dict):
            raise ValueError("Cada task debe ser un objeto")
        kind = item.get("kind")
        objective = item.get("objective")
        if kind not in WORKER_KINDS or not isinstance(objective, str):
            raise ValueError(f"Worker inválido: {item!r}")
        tasks.append({"kind": kind, "objective": objective})
    if {task["kind"] for task in tasks} != set(WORKER_KINDS) or len(tasks) != 3:
        raise ValueError("Se requieren exactamente tracking, billing y communication")
    return tasks


def build_graph(
    model: BaseChatModel, ledger: CostLedger, message_sink: list[Any] | None = None
):
    def orchestrate(state: OrchestratorState) -> dict[str, Any]:
        prompt = f"""Eres el orquestador de Meridian Logistics, empresa ficticia.
Divide el expediente {state['case_id']} en exactamente tres tareas independientes.
Usa una vez cada kind: tracking, billing, communication.
Devuelve solo JSON: {{"tasks":[{{"kind":"tracking","objective":"..."}}]}}.
No resuelvas las tareas y no agregues otros kinds."""
        payload, message = call_json(model, ledger, prompt, label="orchestrator")
        if message_sink is not None:
            message_sink.append(message)
        return {"tasks": _validate_tasks(payload), "planner_raw": payload}

    def dispatch(state: OrchestratorState) -> list[Send]:
        return [
            Send("worker", {"case_id": state["case_id"], "tasks": [task]})
            for task in state["tasks"]
        ]

    def worker(state: OrchestratorState) -> dict[str, list[WorkerOutput]]:
        task = state["tasks"][0]
        shipment = by_id("shipments.json", "case_id", state["case_id"])
        if task["kind"] == "tracking":
            finding = (
                f"{shipment['status']}; retraso {shipment['delay_hours']} h; "
                f"SLA {shipment['sla_hours']} h"
            )
            source = "shipments.json"
        elif task["kind"] == "billing":
            invoice = by_id("invoices.json", "shipment_id", shipment["shipment_id"])
            finding = (
                f"factura {invoice['status']}; solicitud USD "
                f"{invoice['refund_requested_usd']}"
            )
            source = "invoices.json"
        else:
            customer = by_id("customers.json", "customer_id", shipment["customer_id"])
            finding = (
                f"canal {customer['preferred_channel']}; idioma "
                f"{customer['language']}; no prometer reembolso"
            )
            source = "customers.json"
        return {"worker_outputs": [{
            "kind": task["kind"], "finding": finding, "source": source
        }]}

    def aggregate(state: OrchestratorState) -> dict[str, Any]:
        ordered = sorted(state["worker_outputs"], key=lambda item: item["kind"])
        return {"final_report": {item["kind"]: item["finding"] for item in ordered}}

    builder = StateGraph(OrchestratorState)
    builder.add_node("orchestrator", orchestrate)
    builder.add_node("worker", worker)
    builder.add_node("aggregate", aggregate)
    builder.add_edge(START, "orchestrator")
    builder.add_conditional_edges("orchestrator", dispatch, ["worker"])
    builder.add_edge("worker", "aggregate")
    builder.add_edge("aggregate", END)
    return builder.compile()


def run_demo(
    model: BaseChatModel, ledger: CostLedger
) -> tuple[dict[str, Any], list[dict[str, Any]], Any]:
    events: list[dict[str, Any]] = []
    messages: list[Any] = []
    final: OrchestratorState = {}
    for part in build_graph(model, ledger, messages).stream(
        {"case_id": "MX-2048", "worker_outputs": []},
        stream_mode=["updates", "values"],
        version="v2",
    ):
        event = {
            "sequence": len(events) + 1,
            "type": part["type"],
            "namespace": list(part["ns"]),
            "data": part["data"],
        }
        events.append(event)
        if part["type"] == "values":
            final = part["data"]
    outputs = final["worker_outputs"]
    kinds = sorted(item["kind"] for item in outputs)
    result = {
        "case_id": final["case_id"],
        "tasks": final["tasks"],
        "worker_outputs": outputs,
        "fan_in": final["final_report"],
        "key_values": {
            "fan_out": len(final["tasks"]),
            "worker_kinds": kinds,
            "fan_in_outputs": len(outputs),
            "model_calls": len(ledger.calls),
        },
    }
    return result, events, messages[-1]


def main() -> None:
    args = parser_for(LESSON, uses_model=True).parse_args()
    resolve_provider(args)
    started = time.perf_counter()
    ledger = CostLedger(args.provider, args.max_cost_usd)
    model = create_chat_model(args.provider, max_tokens=384, max_budget_usd=args.max_cost_usd)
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
        data_files=("shipments.json", "invoices.json", "customers.json"),
        extra_metadata={
            "claude_sub_metrics_narratable": args.provider != "claude-sub",
        },
    )


if __name__ == "__main__":
    main()
