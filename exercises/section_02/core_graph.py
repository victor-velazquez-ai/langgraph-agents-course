"""Ejercicio 2: evidencia concurrente, rama SLA y retry acotado."""

from __future__ import annotations

import operator
from typing import Annotated, TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.types import RetryPolicy


class TemporaryEvidenceError(ConnectionError):
    pass


class CoreExerciseState(TypedDict, total=False):
    case_id: str
    delay_hours: int
    sla_hours: int
    evidence: Annotated[list[str], operator.add]
    lookup_status: str
    route: str


def carrier_evidence(_: CoreExerciseState) -> dict:
    return {"evidence": ["carrier_scan"]}


def warehouse_evidence(_: CoreExerciseState) -> dict:
    return {"evidence": ["warehouse_scan"]}


def decide_sla(state: CoreExerciseState) -> dict:
    route = "escalate" if state["delay_hours"] > state["sla_hours"] else "monitor"
    return {"route": route}


def build_exercise_graph(*, transient_failures: int = 1):
    attempts = {"count": 0}

    def bounded_lookup(_: CoreExerciseState) -> dict:
        attempts["count"] += 1
        if attempts["count"] <= transient_failures:
            raise TemporaryEvidenceError("lookup transitorio")
        return {"lookup_status": "ok"}

    builder = StateGraph(CoreExerciseState)
    builder.add_node("carrier", carrier_evidence)
    builder.add_node("warehouse", warehouse_evidence)
    builder.add_node(
        "lookup",
        bounded_lookup,
        retry_policy=RetryPolicy(
            initial_interval=0.001,
            max_interval=0.001,
            backoff_factor=1.0,
            max_attempts=2,
            jitter=False,
            retry_on=TemporaryEvidenceError,
        ),
    )
    builder.add_node("decide_sla", decide_sla)
    builder.add_edge(START, "carrier")
    builder.add_edge(START, "warehouse")
    builder.add_edge(["carrier", "warehouse"], "lookup")
    builder.add_edge("lookup", "decide_sla")
    builder.add_edge("decide_sla", END)
    return builder.compile(), attempts
