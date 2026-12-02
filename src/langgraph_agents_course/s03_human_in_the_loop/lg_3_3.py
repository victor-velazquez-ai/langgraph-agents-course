"""lg-3-3: replay y fork desde un checkpoint sin borrar la historia."""

from __future__ import annotations

import time
from typing import TypedDict

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph

from ..common.capture import cli_command, deterministic_identity, save_capture
from ..common.cli import parser_for
from ..common.data import by_id


LESSON = "lg-3-3"
MODULE = "langgraph_agents_course.s03_human_in_the_loop.lg_3_3"


class RouteState(TypedDict, total=False):
    case_id: str
    shipment_id: str
    original_carrier: str
    carrier_override: str
    selected_carrier: str
    idempotency_key: str
    status: str
    effect_status: str
    effect_carrier: str


class NotificationLedger:
    """Efecto externo ficticio protegido por una clave idempotente."""

    def __init__(self) -> None:
        self.effects: dict[str, dict] = {}
        self.attempts: list[dict] = []

    def notify(self, key: str, carrier: str) -> tuple[bool, str]:
        executed = key not in self.effects
        self.effects.setdefault(key, {"carrier": carrier, "status": "notified"})
        effective_carrier = self.effects[key]["carrier"]
        self.attempts.append(
            {
                "key": key,
                "requested_carrier": carrier,
                "executed": executed,
                "effective_carrier": effective_carrier,
            }
        )
        return executed, effective_carrier


def build_graph(ledger: NotificationLedger):
    def load_case(state: RouteState) -> dict:
        shipment = by_id("shipments.json", "case_id", state["case_id"])
        return {
            "shipment_id": shipment["shipment_id"],
            "original_carrier": shipment["carrier"],
            "status": "loaded",
        }

    def select_carrier(state: RouteState) -> dict:
        selected = state.get("carrier_override") or state["original_carrier"]
        return {"selected_carrier": selected, "status": "carrier_selected"}

    def notify_customer(state: RouteState) -> dict:
        executed, effective_carrier = ledger.notify(
            state["idempotency_key"], state["selected_carrier"]
        )
        return {
            "effect_status": "executed" if executed else "deduplicated",
            "effect_carrier": effective_carrier,
            "status": "complete",
        }

    builder = StateGraph(RouteState)
    builder.add_node("load_case", load_case)
    builder.add_node("select_carrier", select_carrier)
    builder.add_node("notify_customer", notify_customer)
    builder.add_edge(START, "load_case")
    builder.add_edge("load_case", "select_carrier")
    builder.add_edge("select_carrier", "notify_customer")
    builder.add_edge("notify_customer", END)
    return builder.compile(checkpointer=InMemorySaver())


def run_demo() -> tuple[dict, list[dict]]:
    ledger = NotificationLedger()
    graph = build_graph(ledger)
    config = {"configurable": {"thread_id": "MX-2048-time-travel"}}
    original = graph.invoke(
        {
            "case_id": "MX-2048",
            "idempotency_key": "customer-notice-MX-2048",
        },
        config,
    )
    history = list(graph.get_state_history(config))
    decision_checkpoint = next(
        snapshot for snapshot in history if snapshot.next == ("select_carrier",)
    )
    checkpoint_id = decision_checkpoint.config["configurable"]["checkpoint_id"]

    replayed = graph.invoke(None, decision_checkpoint.config)
    fork_config = graph.update_state(
        decision_checkpoint.config,
        {"carrier_override": "Blue Mesa Parcel"},
        as_node="load_case",
    )
    forked = graph.invoke(None, fork_config)
    events = [
        {
            "type": "original",
            "carrier": original["selected_carrier"],
            "effect_status": original["effect_status"],
        },
        {
            "type": "checkpoint_selected",
            "checkpoint_id": checkpoint_id,
            "next": list(decision_checkpoint.next),
        },
        {
            "type": "replay",
            "carrier": replayed["selected_carrier"],
            "effect_status": replayed["effect_status"],
        },
        {
            "type": "fork",
            "carrier": forked["selected_carrier"],
            "effect_status": forked["effect_status"],
            "effective_external_carrier": forked["effect_carrier"],
        },
    ]
    result = {
        "thread_id": config["configurable"]["thread_id"],
        "decision_checkpoint_id": checkpoint_id,
        "history_entries_before_time_travel": len(history),
        "original": original,
        "replay": replayed,
        "fork": forked,
        "ledger": {"effects": ledger.effects, "attempts": ledger.attempts},
        "safety_note": (
            "El fork cambia la decisión de estado, pero la misma clave evita "
            "repetir o reemplazar el efecto externo ya ejecutado."
        ),
        "key_values": {
            "checkpoint_next": "select_carrier",
            "original_carrier": original["selected_carrier"],
            "replay_carrier": replayed["selected_carrier"],
            "fork_carrier": forked["selected_carrier"],
            "external_effect_count": len(ledger.effects),
        },
    }
    return result, events


def main() -> None:
    args = parser_for(LESSON, uses_model=False).parse_args()
    started = time.perf_counter()
    result, events = run_demo()
    save_capture(
        capture_dir=args.capture_dir,
        lesson=LESSON,
        command=cli_command(MODULE, args),
        result=result,
        events=events,
        identity=deterministic_identity(),
        cost={"call_count": 0, "total_cost_usd": 0.0},
        started_at=started,
        data_files=("shipments.json",),
    )


if __name__ == "__main__":
    main()
