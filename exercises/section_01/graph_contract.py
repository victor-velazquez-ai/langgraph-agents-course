"""Ejercicio 1: convertir un caso dañado en un contrato ejecutable.

Prueba una regla distinta en ``decide_next_action`` y conserva el contrato:
la decisión no debe ejecutar efectos externos.
"""

from typing import TypedDict

from langgraph.graph import END, START, StateGraph


class DamageCaseState(TypedDict, total=False):
    case_id: str
    damage_reported: bool
    evidence_complete: bool
    next_action: str
    decision_only: bool


def inspect_damage(state: DamageCaseState) -> dict:
    return {
        "evidence_complete": bool(state.get("damage_reported")),
        "decision_only": True,
    }


def decide_next_action(state: DamageCaseState) -> dict:
    action = "request_damage_review" if state["evidence_complete"] else "request_photos"
    return {"next_action": action}


def build_exercise_graph():
    builder = StateGraph(DamageCaseState)
    builder.add_node("inspect_damage", inspect_damage)
    builder.add_node("decide_next_action", decide_next_action)
    builder.add_edge(START, "inspect_damage")
    builder.add_edge("inspect_damage", "decide_next_action")
    builder.add_edge("decide_next_action", END)
    return builder.compile()
