"""lg-6-5: fallos inyectados y salidas observables para equipos de agentes."""

from __future__ import annotations

import json
import time
from typing import Any, TypedDict

from langchain_core.language_models import BaseChatModel
from langgraph.graph import END, START, StateGraph

from ..common.capture import cli_command, save_capture
from ..common.cli import parser_for, resolve_provider
from ..common.costs import CostLedger
from ..common.models import create_chat_model, model_identity
from ._model_io import json_object


LESSON = "lg-6-5"
MODULE = "langgraph_agents_course.s06_multi_agent.lg_6_5"
ALLOWED_CONTEXT_KEYS = {"case_id", "shipment_status", "invoice_status"}


def detect_delegation_cycle(route: list[str], max_hops: int = 4) -> dict[str, Any]:
    visited: set[tuple[str, str]] = set()
    hops: list[tuple[str, str]] = []
    for source, target in zip(route, route[1:]):
        edge = (source, target)
        if edge in visited or len(hops) >= max_hops:
            return {
                "status": "escalated",
                "reason": "delegation_cycle_or_budget_exhausted",
                "hops": [list(item) for item in hops],
            }
        visited.add(edge)
        hops.append(edge)
    repeated_agent = len(route) != len(set(route))
    return {
        "status": "escalated" if repeated_agent else "completed",
        "reason": "agent_revisited" if repeated_agent else "finite_route",
        "hops": [list(item) for item in hops],
    }


def enforce_context_contract(payload: dict[str, Any], max_bytes: int = 180) -> dict[str, Any]:
    filtered = {key: payload[key] for key in payload.keys() & ALLOWED_CONTEXT_KEYS}
    raw_size = len(json.dumps(payload, ensure_ascii=False).encode("utf-8"))
    leaked = sorted(set(payload) - ALLOWED_CONTEXT_KEYS)
    if raw_size > max_bytes or leaked:
        return {
            "status": "degraded",
            "reason": "payload_rejected",
            "raw_bytes": raw_size,
            "removed_keys": leaked,
            "forwarded": filtered,
        }
    return {"status": "accepted", "forwarded": filtered, "raw_bytes": raw_size}


def call_specialist_with_fallback(*, fail: bool) -> dict[str, str]:
    try:
        if fail:
            raise ConnectionError("specialist_unavailable")
        return {"status": "completed", "result": "specialist_ok"}
    except ConnectionError as exc:
        return {"status": "escalated", "reason": str(exc)}


class DelegationState(TypedDict, total=False):
    case_id: str
    specialist: str
    reason: str
    specialist_result: str


def build_delegation_graph(
    model: BaseChatModel, ledger: CostLedger, message_sink: list[Any]
):
    def delegate(state: DelegationState) -> dict[str, str]:
        prompt = f"""El caso ficticio {state['case_id']} trata de una factura y una
solicitud de reembolso. Elige exactamente un especialista entre tracking,
billing y communication. Devuelve solo JSON con specialist y reason."""
        ledger.before_call(prompt, max_output_tokens=180)
        message = model.invoke(prompt)
        ledger.record(message, label="real_delegation")
        message_sink.append(message)
        payload = json_object(message)
        specialist = payload.get("specialist")
        reason = payload.get("reason")
        if specialist not in {"tracking", "billing", "communication"}:
            raise ValueError(f"Especialista inválido: {specialist!r}")
        if not isinstance(reason, str):
            raise ValueError("La delegación necesita reason")
        return {"specialist": specialist, "reason": reason}

    def execute(state: DelegationState) -> dict[str, str]:
        return {"specialist_result": f"{state['specialist']}:visible_success"}

    builder = StateGraph(DelegationState)
    builder.add_node("delegate", delegate)
    builder.add_node("execute", execute)
    builder.add_edge(START, "delegate")
    builder.add_edge("delegate", "execute")
    builder.add_edge("execute", END)
    return builder.compile()


def run_demo(
    model: BaseChatModel, ledger: CostLedger
) -> tuple[dict[str, Any], list[dict[str, Any]], Any]:
    circular = detect_delegation_cycle(
        ["supervisor", "tracking", "billing", "tracking", "billing"]
    )
    oversized = enforce_context_contract({
        "case_id": "MX-2048",
        "shipment_status": "delayed",
        "invoice_status": "paid",
        "private_notes": "x" * 220,
        "full_transcript": "contenido no necesario",
    })
    unavailable = call_specialist_with_fallback(fail=True)
    messages: list[Any] = []
    real = build_delegation_graph(model, ledger, messages).invoke({
        "case_id": "MX-2048"
    })
    failures = {
        "circular_delegation": circular,
        "oversized_payload": oversized,
        "specialist_unavailable": unavailable,
    }
    events = [
        {"sequence": index + 1, "type": name, "result": value}
        for index, (name, value) in enumerate(failures.items())
    ]
    events.append({
        "sequence": len(events) + 1,
        "type": "real_delegation",
        "specialist": real["specialist"],
        "result": real["specialist_result"],
    })
    result = {
        "failure_suite": failures,
        "real_delegation": {
            "specialist": real["specialist"],
            "reason": real["reason"],
            "result": real["specialist_result"],
        },
        "key_values": {
            "circularity_status": circular["status"],
            "payload_status": oversized["status"],
            "specialist_failure_status": unavailable["status"],
            "real_specialist": real["specialist"],
            "silent_successes": 0,
        },
    }
    return result, events, messages[-1]


def main() -> None:
    args = parser_for(LESSON, uses_model=True).parse_args()
    resolve_provider(args)
    started = time.perf_counter()
    ledger = CostLedger(args.provider, args.max_cost_usd)
    model = create_chat_model(args.provider, max_tokens=240, max_budget_usd=args.max_cost_usd)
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
        data_files=("cases.json",),
        extra_metadata={
            "capture_mode": "mixed: deterministic invariants + one real delegation",
            "claude_sub_metrics_narratable": args.provider != "claude-sub",
        },
    )


if __name__ == "__main__":
    main()
