"""lg-6-4: subgrafo de billing con estado privado e interfaz pública."""

from __future__ import annotations

import time
from typing import Any, TypedDict

from langchain_core.language_models import BaseChatModel
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command

from ..common.capture import cli_command, save_capture
from ..common.cli import parser_for, resolve_provider
from ..common.costs import CostLedger
from ..common.data import by_id
from ..common.models import create_chat_model, model_identity
from ._model_io import json_object


LESSON = "lg-6-4"
MODULE = "langgraph_agents_course.s06_multi_agent.lg_6_4"
PRIVATE_KEYS = {"audit_notes", "invoice_private", "model_decision"}


class OperationsState(TypedDict, total=False):
    case_id: str
    invoice_id: str
    billing_request: str
    billing_result: dict[str, Any]
    operations_status: str


class BillingPrivateState(TypedDict, total=False):
    case_id: str
    invoice_id: str
    billing_request: str
    billing_result: dict[str, Any]
    audit_notes: list[str]
    invoice_private: dict[str, Any]
    model_decision: dict[str, Any]


def build_billing_subgraph(
    model: BaseChatModel,
    ledger: CostLedger,
    message_sink: list[Any],
):
    def load_private(state: BillingPrivateState) -> dict[str, Any]:
        invoice = by_id("invoices.json", "invoice_id", state["invoice_id"])
        return {
            "invoice_private": invoice,
            "audit_notes": [
                "Fuente: invoices.json",
                "La aprobación humana es obligatoria antes del efecto.",
            ],
        }

    def decide(state: BillingPrivateState) -> dict[str, Any]:
        public_facts = {
            "invoice_id": state["invoice_id"],
            "refund_requested_usd": state["invoice_private"]["refund_requested_usd"],
            "invoice_status": state["invoice_private"]["status"],
        }
        prompt = f"""Eres el equipo interno de billing. Datos: {public_facts}.
Devuelve solo JSON con recommendation y reason. No afirmes que el reembolso
fue ejecutado; solo recomienda revisión o rechazo."""
        ledger.before_call(prompt, max_output_tokens=220)
        message = model.invoke(prompt)
        ledger.record(message, label="billing_subgraph:decision")
        message_sink.append(message)
        decision = json_object(message)
        if not all(isinstance(decision.get(key), str) for key in ("recommendation", "reason")):
            raise ValueError("Billing debe devolver recommendation y reason")
        return {"model_decision": decision}

    def policy_gate(state: BillingPrivateState) -> Command:
        amount = state["invoice_private"]["refund_requested_usd"]
        public_result = {
            "invoice_id": state["invoice_id"],
            "requested_usd": amount,
            "recommendation": state["model_decision"]["recommendation"],
            "reason": state["model_decision"]["reason"],
            "requires_human_review": amount >= 1500,
        }
        return Command(
            graph=Command.PARENT,
            goto="human_review" if amount >= 1500 else "complete",
            update={"billing_result": public_result},
        )

    child = StateGraph(BillingPrivateState)
    child.add_node("load_private", load_private)
    child.add_node("decide", decide)
    child.add_node("policy_gate", policy_gate)
    child.add_edge(START, "load_private")
    child.add_edge("load_private", "decide")
    child.add_edge("decide", "policy_gate")
    child.add_edge("policy_gate", END)
    return child.compile()


def build_graph(
    model: BaseChatModel, ledger: CostLedger, message_sink: list[Any]
):
    billing_team = build_billing_subgraph(model, ledger, message_sink)

    def human_review(state: OperationsState) -> dict[str, str]:
        return {"operations_status": (
            f"pending_human_review:{state['billing_result']['invoice_id']}"
        )}

    def complete(_: OperationsState) -> dict[str, str]:
        return {"operations_status": "billing_complete"}

    parent = StateGraph(OperationsState)
    parent.add_node("billing_team", billing_team)
    parent.add_node("human_review", human_review)
    parent.add_node("complete", complete)
    parent.add_edge(START, "billing_team")
    parent.add_edge("human_review", END)
    parent.add_edge("complete", END)
    return parent.compile()


def run_demo(
    model: BaseChatModel, ledger: CostLedger
) -> tuple[dict[str, Any], list[dict[str, Any]], Any]:
    messages: list[Any] = []
    events: list[dict[str, Any]] = []
    final: OperationsState = {}
    initial: OperationsState = {
        "case_id": "MX-2048",
        "invoice_id": "INV-7781",
        "billing_request": "Evaluar la solicitud sin ejecutar el reembolso.",
    }
    for part in build_graph(model, ledger, messages).stream(
        initial, stream_mode=["updates", "values"], version="v2"
    ):
        events.append({
            "sequence": len(events) + 1,
            "type": part["type"],
            "namespace": list(part["ns"]),
            "data": part["data"],
        })
        if part["type"] == "values":
            final = part["data"]
    leaked = sorted(PRIVATE_KEYS.intersection(final))
    result = {
        "public_state": final,
        "forbidden_private_keys": sorted(PRIVATE_KEYS),
        "leaked_private_keys": leaked,
        "key_values": {
            "operations_status": final["operations_status"],
            "requires_human_review": final["billing_result"]["requires_human_review"],
            "private_keys_leaked": len(leaked),
            "used_command_parent": True,
            "model_calls": len(ledger.calls),
        },
    }
    return result, events, messages[-1]


def main() -> None:
    args = parser_for(LESSON, uses_model=True).parse_args()
    resolve_provider(args)
    started = time.perf_counter()
    ledger = CostLedger(args.provider, args.max_cost_usd)
    model = create_chat_model(args.provider, max_tokens=300, max_budget_usd=args.max_cost_usd)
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
        data_files=("invoices.json",),
        extra_metadata={
            "claude_sub_metrics_narratable": args.provider != "claude-sub",
        },
    )


if __name__ == "__main__":
    main()
