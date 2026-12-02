"""lg-2-2: edges fijos, routing condicional y ``Command`` en un ciclo finito."""

from __future__ import annotations

import time
from typing import Literal, TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.types import Command

from ..common.capture import deterministic_identity, save_capture
from ..common.cli import parser_for
from ._output import frozen_command, terminal_outputs


LESSON = "lg-2-2"
MODULE = "langgraph_agents_course.s02_core.lg_2_2"


class IncidentState(TypedDict):
    case_id: str
    delay_hours: int
    sla_hours: int
    verification_results: list[Literal["unknown", "recovered"]]
    max_checks: int
    checks: int
    route: str
    sequence: list[str]


def inspect_sla(state: IncidentState) -> dict:
    return {"sequence": [*state["sequence"], "inspect_sla"]}


def route_from_sla(state: IncidentState) -> Literal["verify", "resolve"]:
    """El edge condicional decide con estado, pero no lo modifica."""
    return "verify" if state["delay_hours"] > state["sla_hours"] else "resolve"


def verify(state: IncidentState) -> Command[Literal["wait", "resolve", "escalate"]]:
    """Command actualiza estado y elige el siguiente nodo en una operación."""
    checks = state["checks"] + 1
    observed = state["verification_results"][
        min(checks - 1, len(state["verification_results"]) - 1)
    ]
    if observed == "recovered":
        target = "resolve"
    elif checks >= state["max_checks"]:
        target = "escalate"
    else:
        target = "wait"
    return Command(
        update={
            "checks": checks,
            "route": target,
            "sequence": [*state["sequence"], "verify"],
        },
        goto=target,
    )


def wait_and_recheck(state: IncidentState) -> dict:
    return {"sequence": [*state["sequence"], "wait"]}


def resolve(state: IncidentState) -> dict:
    return {"route": "resolved", "sequence": [*state["sequence"], "resolve"]}


def escalate(state: IncidentState) -> dict:
    return {"route": "escalated", "sequence": [*state["sequence"], "escalate"]}


def build_graph():
    builder = StateGraph(IncidentState)
    builder.add_node("inspect_sla", inspect_sla)
    builder.add_node(
        "verify", verify, destinations=("wait", "resolve", "escalate")
    )
    builder.add_node("wait", wait_and_recheck)
    builder.add_node("resolve", resolve)
    builder.add_node("escalate", escalate)

    # Edge fijo: el contrato siempre empieza inspeccionando el SLA.
    builder.add_edge(START, "inspect_sla")
    # Edge condicional: el estado elige una ruta sin producir un update.
    builder.add_conditional_edges(
        "inspect_sla", route_from_sla, {"verify": "verify", "resolve": "resolve"}
    )
    # Edge fijo dentro del ciclo; Command decide cuándo salir.
    builder.add_edge("wait", "verify")
    builder.add_edge("resolve", END)
    builder.add_edge("escalate", END)
    return builder.compile()


def incident(
    case_id: str,
    *,
    delay_hours: int,
    results: list[Literal["unknown", "recovered"]],
    max_checks: int,
) -> IncidentState:
    return {
        "case_id": case_id,
        "delay_hours": delay_hours,
        "sla_hours": 18,
        "verification_results": results,
        "max_checks": max_checks,
        "checks": 0,
        "route": "new",
        "sequence": [],
    }


def run_demo() -> tuple[dict, list[dict]]:
    graph = build_graph()
    on_time = graph.invoke(
        incident("MX-ON-TIME", delay_hours=8, results=["recovered"], max_checks=2)
    )
    rechecked = graph.invoke(
        incident(
            "MX-RECHECK",
            delay_hours=20,
            results=["unknown", "recovered"],
            max_checks=3,
        )
    )
    escalated = graph.invoke(
        incident("MX-2048", delay_hours=31, results=["unknown"], max_checks=1)
    )

    runs = [on_time, rechecked, escalated]
    events = [
        {
            "type": "node",
            "case_id": run["case_id"],
            "node": node,
            "step": step,
        }
        for run in runs
        for step, node in enumerate(run["sequence"], start=1)
    ]
    result = {
        "on_time_resolution": on_time,
        "finite_recheck_cycle": rechecked,
        "sla_escalation": escalated,
        "control_contract": {
            "fixed_edge": "START -> inspect_sla; wait -> verify",
            "conditional_edge": "inspect_sla -> resolve | verify",
            "command": "verify actualiza checks y elige wait | resolve | escalate",
        },
        "key_values": {
            "recheck_count": rechecked["checks"],
            "recheck_final_route": rechecked["route"],
            "sla_final_route": escalated["route"],
            "max_cycle_budget": rechecked["max_checks"],
        },
    }
    return result, events


def main() -> None:
    args = parser_for(LESSON, uses_model=False).parse_args()
    started = time.perf_counter()
    result, events = run_demo()
    stdout, ansi = terminal_outputs(LESSON, result)
    save_capture(
        capture_dir=args.capture_dir,
        lesson=LESSON,
        command=frozen_command(MODULE, args),
        result=result,
        events=events,
        identity=deterministic_identity(),
        cost={"call_count": 0, "total_cost_usd": 0.0},
        started_at=started,
        stdout_text=stdout,
        ansi_text=ansi,
    )


if __name__ == "__main__":
    main()
