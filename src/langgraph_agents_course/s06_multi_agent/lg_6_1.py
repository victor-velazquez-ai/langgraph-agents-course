"""lg-6-1: compara baseline y equipo con los mismos tres expedientes."""

from __future__ import annotations

import time
from typing import Any, TypedDict

from langchain_core.language_models import BaseChatModel
from langgraph.graph import END, START, StateGraph

from ..common.capture import cli_command, save_capture
from ..common.cli import parser_for, resolve_provider
from ..common.costs import CostLedger
from ..common.data import by_id, load_data
from ..common.models import create_chat_model, model_identity, usage_from_message
from ._model_io import json_object


LESSON = "lg-6-1"
MODULE = "langgraph_agents_course.s06_multi_agent.lg_6_1"
CASES = ("MX-2048", "MX-2051", "MX-2057")


class ComparisonState(TypedDict, total=False):
    case_id: str
    facts: dict[str, Any]
    tracking: dict[str, Any]
    billing: dict[str, Any]
    answer: dict[str, Any]


def facts_for_case(case_id: str) -> dict[str, Any]:
    shipment = by_id("shipments.json", "case_id", case_id)
    invoice = next(
        (item for item in load_data("invoices.json")
         if item["shipment_id"] == shipment["shipment_id"]),
        None,
    )
    return {
        "case_id": case_id,
        "status": shipment["status"],
        "delay_hours": shipment["delay_hours"],
        "sla_hours": shipment["sla_hours"],
        "invoice_status": invoice["status"] if invoice else "not_applicable",
        "refund_requested_usd": invoice["refund_requested_usd"] if invoice else 0,
    }


def expected_answer(facts: dict[str, Any]) -> dict[str, Any]:
    late = facts["delay_hours"] > facts["sla_hours"]
    return {
        "late": late,
        "invoice_status": facts["invoice_status"],
        "needs_human_approval": facts["refund_requested_usd"] > 0,
    }


def verify_answer(answer: dict[str, Any], facts: dict[str, Any]) -> dict[str, Any]:
    expected = expected_answer(facts)
    checks = {key: answer.get(key) == value for key, value in expected.items()}
    return {"checks": checks, "passed": sum(checks.values()), "total": len(checks)}


def _call(
    model: BaseChatModel,
    ledger: CostLedger,
    prompt: str,
    label: str,
    messages: list[Any],
) -> dict[str, Any]:
    ledger.before_call(prompt, max_output_tokens=180)
    message = model.invoke(prompt)
    ledger.record(message, label=label)
    messages.append(message)
    return json_object(message)


def build_baseline_graph(
    model: BaseChatModel, ledger: CostLedger, messages: list[Any]
):
    def single_agent(state: ComparisonState) -> dict[str, Any]:
        prompt = f"""Analiza este expediente ficticio: {state['facts']}.
Devuelve solo JSON con late (booleano), invoice_status (texto) y
needs_human_approval (booleano). No agregues campos."""
        return {"answer": _call(
            model, ledger, prompt, f"{state['case_id']}:baseline", messages
        )}

    builder = StateGraph(ComparisonState)
    builder.add_node("single_agent", single_agent)
    builder.add_edge(START, "single_agent")
    builder.add_edge("single_agent", END)
    return builder.compile()


def build_team_graph(
    model: BaseChatModel, ledger: CostLedger, messages: list[Any]
):
    def tracking_agent(state: ComparisonState) -> dict[str, Any]:
        facts = {key: state["facts"][key] for key in (
            "status", "delay_hours", "sla_hours"
        )}
        prompt = (
            f"Especialista de tracking. Datos: {facts}. "
            "Devuelve solo JSON: {\"late\": booleano}."
        )
        return {"tracking": _call(
            model, ledger, prompt, f"{state['case_id']}:team:tracking", messages
        )}

    def billing_agent(state: ComparisonState) -> dict[str, Any]:
        facts = {key: state["facts"][key] for key in (
            "invoice_status", "refund_requested_usd"
        )}
        prompt = (
            f"Especialista de billing. Datos: {facts}. Devuelve solo JSON con "
            "invoice_status (texto) y needs_human_approval (booleano)."
        )
        return {"billing": _call(
            model, ledger, prompt, f"{state['case_id']}:team:billing", messages
        )}

    def synthesize(state: ComparisonState) -> dict[str, Any]:
        return {"answer": {
            "late": state["tracking"].get("late"),
            "invoice_status": state["billing"].get("invoice_status"),
            "needs_human_approval": state["billing"].get("needs_human_approval"),
        }}

    builder = StateGraph(ComparisonState)
    builder.add_node("tracking_agent", tracking_agent)
    builder.add_node("billing_agent", billing_agent)
    builder.add_node("synthesize", synthesize)
    builder.add_edge(START, "tracking_agent")
    builder.add_edge(START, "billing_agent")
    builder.add_edge("tracking_agent", "synthesize")
    builder.add_edge("billing_agent", "synthesize")
    builder.add_edge("synthesize", END)
    return builder.compile()


def _token_total(messages: list[Any]) -> int:
    return sum(usage_from_message(message)["total_tokens"] for message in messages)


def run_demo(
    model: BaseChatModel, ledger: CostLedger
) -> tuple[dict[str, Any], list[dict[str, Any]], Any]:
    events: list[dict[str, Any]] = []
    observed: list[Any] = []
    cases: list[dict[str, Any]] = []
    for case_id in CASES:
        facts = facts_for_case(case_id)

        baseline_messages: list[Any] = []
        start = time.perf_counter()
        baseline = build_baseline_graph(model, ledger, baseline_messages).invoke({
            "case_id": case_id, "facts": facts
        })
        baseline_latency = time.perf_counter() - start
        observed.extend(baseline_messages)

        team_messages: list[Any] = []
        start = time.perf_counter()
        team = build_team_graph(model, ledger, team_messages).invoke({
            "case_id": case_id, "facts": facts
        })
        team_latency = time.perf_counter() - start
        observed.extend(team_messages)

        comparison = {
            "case_id": case_id,
            "baseline": {
                "answer": baseline["answer"],
                "verification": verify_answer(baseline["answer"], facts),
                "calls": len(baseline_messages),
                "tokens": _token_total(baseline_messages),
                "latency_seconds": round(baseline_latency, 3),
                "steps": 1,
            },
            "team": {
                "answer": team["answer"],
                "verification": verify_answer(team["answer"], facts),
                "calls": len(team_messages),
                "tokens": _token_total(team_messages),
                "latency_seconds": round(team_latency, 3),
                "steps": 3,
            },
        }
        cases.append(comparison)
        events.append({"type": "architecture_comparison", **comparison})

    result = {
        "cases": cases,
        "conclusion": (
            "No hay ganador universal: el equipo compra aislamiento y paralelismo "
            "a cambio de más llamadas y puntos de fallo."
        ),
        "key_values": {
            "cases": len(cases),
            "baseline_calls": sum(item["baseline"]["calls"] for item in cases),
            "team_calls": sum(item["team"]["calls"] for item in cases),
            "baseline_checks": sum(item["baseline"]["verification"]["passed"] for item in cases),
            "team_checks": sum(item["team"]["verification"]["passed"] for item in cases),
        },
    }
    return result, events, observed[-1]


def main() -> None:
    args = parser_for(LESSON, uses_model=True).parse_args()
    resolve_provider(args)
    started = time.perf_counter()
    ledger = CostLedger(args.provider, args.max_cost_usd)
    model = create_chat_model(args.provider, max_tokens=256, max_budget_usd=args.max_cost_usd)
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
            "claude_sub_metrics_narratable": False if args.provider == "claude-sub" else True,
            "metric_note": (
                "Para claude-sub no narrar tokens, costo ni latencia como métricas API."
                if args.provider == "claude-sub" else None
            ),
        },
    )


if __name__ == "__main__":
    main()
