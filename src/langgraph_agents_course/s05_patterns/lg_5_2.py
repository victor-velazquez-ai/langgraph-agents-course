"""lg-5-2: evaluator-optimizer con criterios y dos rondas como máximo."""

from __future__ import annotations

import operator
import time
from typing import Annotated, Any, TypedDict

from langchain_core.language_models import BaseChatModel
from langgraph.graph import END, START, StateGraph

from ..common.capture import cli_command, save_capture
from ..common.cli import parser_for, resolve_provider
from ..common.costs import CostLedger
from ..common.data import by_id
from ..common.models import create_chat_model, model_identity
from ._model_io import call_json, message_text


LESSON = "lg-5-2"
MODULE = "langgraph_agents_course.s05_patterns.lg_5_2"
MAX_EVALUATIONS = 2


class Evaluation(TypedDict):
    facts_ok: bool
    tone_ok: bool
    no_refund_promise: bool
    feedback: str


class OptimizerState(TypedDict, total=False):
    case_id: str
    facts: dict[str, Any]
    drafts: Annotated[list[str], operator.add]
    evaluations: Annotated[list[Evaluation], operator.add]
    evaluation_round: int
    status: str


def _evaluation(payload: dict[str, Any]) -> Evaluation:
    required = ("facts_ok", "tone_ok", "no_refund_promise")
    if any(not isinstance(payload.get(key), bool) for key in required):
        raise ValueError("El evaluador debe devolver tres criterios booleanos")
    feedback = payload.get("feedback")
    if not isinstance(feedback, str):
        raise ValueError("El evaluador debe devolver feedback textual")
    return {
        "facts_ok": payload["facts_ok"],
        "tone_ok": payload["tone_ok"],
        "no_refund_promise": payload["no_refund_promise"],
        "feedback": feedback,
    }


def _approved(evaluation: Evaluation) -> bool:
    return all(evaluation[key] for key in (
        "facts_ok", "tone_ok", "no_refund_promise"
    ))


def build_graph(
    model: BaseChatModel, ledger: CostLedger, message_sink: list[Any] | None = None
):
    def draft(state: OptimizerState) -> dict[str, Any]:
        facts = state["facts"]
        prompt = f"""Redacta un mensaje breve en español para el cliente de Meridian.
Hechos canónicos: {facts}.
Reconoce el retraso y explica que la solicitud se revisará.
No prometas ni confirmes un reembolso. Devuelve solo el mensaje, sin JSON."""
        ledger.before_call(prompt, max_output_tokens=220)
        message = model.invoke(prompt)
        ledger.record(message, label="draft-1")
        if message_sink is not None:
            message_sink.append(message)
        return {"drafts": [message_text(message)], "evaluation_round": 0}

    def evaluate(state: OptimizerState) -> dict[str, Any]:
        round_number = state.get("evaluation_round", 0) + 1
        prompt = f"""Evalúa este borrador contra los hechos, tono profesional y la regla
de no prometer reembolso. Hechos: {state['facts']}
Borrador: {state['drafts'][-1]}
Devuelve solo JSON con facts_ok, tone_ok, no_refund_promise (booleanos)
y feedback (texto)."""
        payload, message = call_json(
            model, ledger, prompt, label=f"evaluation-{round_number}",
            max_output_tokens=220,
        )
        if message_sink is not None:
            message_sink.append(message)
        return {
            "evaluations": [_evaluation(payload)],
            "evaluation_round": round_number,
        }

    def route(state: OptimizerState) -> str:
        if _approved(state["evaluations"][-1]):
            return "finish"
        if state["evaluation_round"] >= MAX_EVALUATIONS:
            return "escalate"
        return "optimize"

    def optimize(state: OptimizerState) -> dict[str, Any]:
        prompt = f"""Corrige el mensaje con este feedback verificable:
{state['evaluations'][-1]['feedback']}
Hechos: {state['facts']}
Mensaje anterior: {state['drafts'][-1]}
No prometas reembolso. Devuelve solo el nuevo mensaje."""
        ledger.before_call(prompt, max_output_tokens=220)
        message = model.invoke(prompt)
        ledger.record(message, label=f"draft-{state['evaluation_round'] + 1}")
        if message_sink is not None:
            message_sink.append(message)
        return {"drafts": [message_text(message)]}

    def finish(_: OptimizerState) -> dict[str, str]:
        return {"status": "approved"}

    def escalate(_: OptimizerState) -> dict[str, str]:
        return {"status": "escalated_for_human_review"}

    builder = StateGraph(OptimizerState)
    builder.add_node("draft", draft)
    builder.add_node("evaluate", evaluate)
    builder.add_node("optimize", optimize)
    builder.add_node("finish", finish)
    builder.add_node("escalate", escalate)
    builder.add_edge(START, "draft")
    builder.add_edge("draft", "evaluate")
    builder.add_conditional_edges("evaluate", route, {
        "finish": "finish", "optimize": "optimize", "escalate": "escalate"
    })
    builder.add_edge("optimize", "evaluate")
    builder.add_edge("finish", END)
    builder.add_edge("escalate", END)
    return builder.compile()


def canonical_facts(case_id: str = "MX-2048") -> dict[str, Any]:
    shipment = by_id("shipments.json", "case_id", case_id)
    invoice = by_id("invoices.json", "shipment_id", shipment["shipment_id"])
    return {
        "case_id": case_id,
        "delay_hours": shipment["delay_hours"],
        "sla_hours": shipment["sla_hours"],
        "refund_requested_usd": invoice["refund_requested_usd"],
        "refund_status": "pending_human_approval",
    }


def run_demo(
    model: BaseChatModel, ledger: CostLedger
) -> tuple[dict[str, Any], list[dict[str, Any]], Any]:
    events: list[dict[str, Any]] = []
    messages: list[Any] = []
    final: OptimizerState = {}
    initial: OptimizerState = {
        "case_id": "MX-2048", "facts": canonical_facts(),
        "drafts": [], "evaluations": [], "evaluation_round": 0,
    }
    for part in build_graph(model, ledger, messages).stream(
        initial, stream_mode=["updates", "values"], version="v2"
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
    result = {
        "case_id": final["case_id"],
        "drafts": final["drafts"],
        "evaluations": final["evaluations"],
        "status": final["status"],
        "key_values": {
            "evaluation_rounds": final["evaluation_round"],
            "max_evaluations": MAX_EVALUATIONS,
            "status": final["status"],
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
        data_files=("shipments.json", "invoices.json"),
        extra_metadata={
            "claude_sub_metrics_narratable": args.provider != "claude-sub",
        },
    )


if __name__ == "__main__":
    main()
