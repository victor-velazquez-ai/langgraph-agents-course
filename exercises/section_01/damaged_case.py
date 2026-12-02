"""Starter: convierte un reporte de daño en un contrato de grafo finito."""

from __future__ import annotations

from typing import Literal, TypedDict

from langgraph.graph import END, START, StateGraph


class DamagedCaseState(TypedDict):
    case_id: str
    damage_reported: bool
    inspection: str
    decision: str
    status: str
    external_effect_executed: bool


def inspect(state: DamagedCaseState) -> dict:
    inspection = "damage_confirmed" if state["damage_reported"] else "no_damage"
    return {"inspection": inspection, "status": "inspected"}


def route(state: DamagedCaseState) -> Literal["documents", "close"]:
    return "documents" if state["inspection"] == "damage_confirmed" else "close"


def request_documents(_: DamagedCaseState) -> dict:
    # El grafo decide; una integración externa ejecutaría el efecto después.
    return {"decision": "request_documents", "status": "ready"}


def close_case(_: DamagedCaseState) -> dict:
    return {"decision": "close", "status": "ready"}


def build_graph():
    builder = StateGraph(DamagedCaseState)
    builder.add_node("inspect", inspect)
    builder.add_node("request_documents", request_documents)
    builder.add_node("close", close_case)
    builder.add_edge(START, "inspect")
    builder.add_conditional_edges(
        "inspect", route, {"documents": "request_documents", "close": "close"}
    )
    builder.add_edge("request_documents", END)
    builder.add_edge("close", END)
    return builder.compile()


def run_case(case_id: str, *, damage_reported: bool) -> DamagedCaseState:
    return build_graph().invoke(
        {
            "case_id": case_id,
            "damage_reported": damage_reported,
            "inspection": "pending",
            "decision": "pending",
            "status": "new",
            "external_effect_executed": False,
        }
    )
