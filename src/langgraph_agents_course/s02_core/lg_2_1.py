"""lg-2-1: reducers correctos frente a updates concurrentes."""

from __future__ import annotations

import operator
import time
from typing import Annotated, TypedDict

from langgraph.graph import END, START, StateGraph

from ..common.capture import deterministic_identity, save_capture
from ..common.cli import parser_for
from ._output import frozen_command, terminal_outputs


LESSON = "lg-2-1"
MODULE = "langgraph_agents_course.s02_core.lg_2_1"


class TrackingState(TypedDict):
    case_id: str
    events: Annotated[list[dict], operator.add]


def carrier_update(_: TrackingState) -> dict:
    return {
        "events": [
            {"source": "carrier", "status": "delayed", "shipment_id": "SHP-2048"}
        ]
    }


def warehouse_update(_: TrackingState) -> dict:
    return {
        "events": [
            {"source": "warehouse", "dock": "D-14", "shipment_id": "SHP-2048"}
        ]
    }


def build_graph():
    builder = StateGraph(TrackingState)
    builder.add_node("carrier", carrier_update)
    builder.add_node("warehouse", warehouse_update)
    builder.add_edge(START, "carrier")
    builder.add_edge(START, "warehouse")
    builder.add_edge("carrier", END)
    builder.add_edge("warehouse", END)
    return builder.compile()


def naive_overwrite(*updates: dict) -> dict:
    """Imita un estado sin reducer: el último update reemplaza el anterior."""
    state: dict = {}
    for update in updates:
        state.update(update)
    return state


def run_demo() -> tuple[dict, list[dict]]:
    initial: TrackingState = {"case_id": "MX-2048", "events": []}
    final = build_graph().invoke(initial)
    carrier = carrier_update(initial)
    warehouse = warehouse_update(initial)
    naive = naive_overwrite(carrier, warehouse)

    # operator.add es asociativo: el agrupamiento no altera el resultado.
    left_grouped = operator.add(operator.add([], carrier["events"]), warehouse["events"])
    right_grouped = operator.add([], operator.add(carrier["events"], warehouse["events"]))
    events = [
        {
            "sequence": index,
            "type": "parallel_write",
            "node": item["source"],
            "update": item,
        }
        for index, item in enumerate(final["events"], start=1)
    ]
    result = {
        "case_id": final["case_id"],
        "reducer_events": final["events"],
        "naive_overwrite_events": naive["events"],
        "lost_by_naive_overwrite": len(final["events"]) - len(naive["events"]),
        "associativity_check": left_grouped == right_grouped,
        "key_values": {
            "parallel_writes": 2,
            "events_preserved": len(final["events"]),
            "naive_events_preserved": len(naive["events"]),
            "associative_reducer": left_grouped == right_grouped,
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
