"""Ejercicio: completar approve, edit y reject sin duplicar efectos.

La implementación inicial es funcional para que ``make check`` sea verde. Cambia
las reglas o añade campos y usa el verificador como red de seguridad.
"""

from __future__ import annotations

from typing import TypedDict

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt


class ExerciseState(TypedDict, total=False):
    refund_usd: int
    edited_refund_usd: int
    idempotency_key: str
    decision: str
    status: str


class ExerciseLedger:
    def __init__(self) -> None:
        self.effects: dict[str, int] = {}

    def apply_once(self, key: str, amount: int) -> bool:
        if key in self.effects:
            return False
        self.effects[key] = amount
        return True


def build_refund_graph(ledger: ExerciseLedger):
    def review(state: ExerciseState) -> dict:
        response = interrupt({"amount_usd": state["refund_usd"]})
        update = {"decision": response["decision"]}
        if response["decision"] == "edit":
            update["edited_refund_usd"] = response["amount_usd"]
        return update

    def route(state: ExerciseState) -> str:
        return state["decision"]

    def edit(state: ExerciseState) -> dict:
        return {
            "refund_usd": state["edited_refund_usd"],
            "status": "awaiting_approval",
        }

    def approve(state: ExerciseState) -> dict:
        ledger.apply_once(state["idempotency_key"], state["refund_usd"])
        return {"status": "approved"}

    def reject(_: ExerciseState) -> dict:
        return {"status": "rejected"}

    builder = StateGraph(ExerciseState)
    builder.add_node("review", review)
    builder.add_node("edit", edit)
    builder.add_node("approve", approve)
    builder.add_node("reject", reject)
    builder.add_edge(START, "review")
    builder.add_conditional_edges(
        "review",
        route,
        {"approve": "approve", "edit": "edit", "reject": "reject"},
    )
    builder.add_edge("edit", "review")
    builder.add_edge("approve", END)
    builder.add_edge("reject", END)
    return builder.compile(checkpointer=InMemorySaver())
