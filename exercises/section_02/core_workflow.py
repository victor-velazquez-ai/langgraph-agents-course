"""Starter: reducer, ciclo finito y retry para el núcleo de LangGraph."""

from __future__ import annotations

import operator
from typing import Annotated, TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.types import RetryPolicy


class EvidenceState(TypedDict):
    case_id: str
    delay_hours: int
    sla_hours: int
    evidence: Annotated[list[str], operator.add]
    route: str


def tracking_evidence(_: EvidenceState) -> dict:
    return {"evidence": ["tracking:SHP-2051"]}


def billing_evidence(_: EvidenceState) -> dict:
    return {"evidence": ["billing:INV-7784"]}


def decide(state: EvidenceState) -> dict:
    return {"route": "escalate" if state["delay_hours"] > state["sla_hours"] else "close"}


def build_evidence_graph():
    builder = StateGraph(EvidenceState)
    builder.add_node("tracking", tracking_evidence)
    builder.add_node("billing", billing_evidence)
    builder.add_node("decide", decide)
    builder.add_edge(START, "tracking")
    builder.add_edge(START, "billing")
    builder.add_edge(["tracking", "billing"], "decide")
    builder.add_edge("decide", END)
    return builder.compile()


class CycleState(TypedDict):
    delay_hours: int
    sla_hours: int
    checks: int
    max_checks: int
    route: str


def verify_sla(state: CycleState) -> dict:
    checks = state["checks"] + 1
    if state["delay_hours"] <= state["sla_hours"]:
        route = "resolved"
    elif checks >= state["max_checks"]:
        route = "escalated"
    else:
        route = "recheck"
    return {"checks": checks, "route": route}


def continue_cycle(state: CycleState) -> str:
    return "again" if state["route"] == "recheck" else "done"


def build_finite_cycle():
    builder = StateGraph(CycleState)
    builder.add_node("verify", verify_sla)
    builder.add_edge(START, "verify")
    builder.add_conditional_edges(
        "verify", continue_cycle, {"again": "verify", "done": END}
    )
    return builder.compile()


class RetryState(TypedDict, total=False):
    value: str
    attempts: int


def run_transient_lookup(*, failures: int, max_attempts: int) -> tuple[dict, int]:
    attempts = 0

    def lookup(_: RetryState) -> dict:
        nonlocal attempts
        attempts += 1
        if attempts <= failures:
            raise ConnectionError("fallo transitorio inyectado")
        return {"value": "ok", "attempts": attempts}

    builder = StateGraph(RetryState)
    builder.add_node(
        "lookup",
        lookup,
        retry_policy=RetryPolicy(
            initial_interval=0.0,
            max_interval=0.0,
            max_attempts=max_attempts,
            jitter=False,
            retry_on=ConnectionError,
        ),
    )
    builder.add_edge(START, "lookup")
    builder.add_edge("lookup", END)
    return builder.compile().invoke({}), attempts
