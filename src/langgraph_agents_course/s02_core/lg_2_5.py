"""lg-2-5: streaming v2 de updates y eventos custom tipados."""

from __future__ import annotations

import time
from typing import TypedDict

from langgraph.config import get_stream_writer
from langgraph.graph import END, START, StateGraph

from ..common.capture import deterministic_identity, save_capture
from ..common.cli import parser_for
from ..common.data import by_id
from ._output import frozen_command, terminal_outputs


LESSON = "lg-2-5"
MODULE = "langgraph_agents_course.s02_core.lg_2_5"


class ProgressState(TypedDict, total=False):
    case_id: str
    shipment_id: str
    invoice_id: str
    tracking_status: str
    invoice_status: str


def tracking(state: ProgressState) -> dict:
    shipment = by_id("shipments.json", "shipment_id", state["shipment_id"])
    writer = get_stream_writer()
    writer(
        {
            "event": "progress",
            "stage": "tracking",
            "percent": 40,
            "shipment_id": shipment["shipment_id"],
        }
    )
    return {"tracking_status": shipment["status"]}


def billing(state: ProgressState) -> dict:
    invoice = by_id("invoices.json", "invoice_id", state["invoice_id"])
    writer = get_stream_writer()
    writer(
        {
            "event": "progress",
            "stage": "billing",
            "percent": 90,
            "invoice_id": invoice["invoice_id"],
        }
    )
    return {"invoice_status": invoice["status"]}


def build_graph():
    builder = StateGraph(ProgressState)
    builder.add_node("tracking", tracking)
    builder.add_node("billing", billing)
    builder.add_edge(START, "tracking")
    builder.add_edge("tracking", "billing")
    builder.add_edge("billing", END)
    return builder.compile()


def run_demo() -> tuple[dict, list[dict]]:
    events: list[dict] = []
    final_state: ProgressState = {
        "case_id": "MX-2048",
        "shipment_id": "SHP-2048",
        "invoice_id": "INV-7781",
    }
    for part in build_graph().stream(
        final_state,
        stream_mode=["updates", "custom", "messages"],
        version="v2",
    ):
        event = {
            "sequence": len(events) + 1,
            "type": part["type"],
            "namespace": list(part["ns"]),
            "data": part["data"],
        }
        events.append(event)
        if part["type"] == "updates":
            for update in part["data"].values():
                final_state.update(update)

    modes = [event["type"] for event in events]
    result = {
        "events": events,
        "final_state": final_state,
        "requested_stream_modes": ["updates", "custom", "messages"],
        "messages_note": (
            "El canal messages no emitió eventos porque este grafo no llama un LLM."
        ),
        "consumer_rule": "La UI consume type, namespace y data; no analiza texto.",
        "key_values": {
            "event_count": len(events),
            "custom_events": modes.count("custom"),
            "update_events": modes.count("updates"),
            "message_events": modes.count("messages"),
            "stream_version": "v2",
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
        data_files=("shipments.json", "invoices.json"),
        stdout_text=stdout,
        ansi_text=ansi,
    )


if __name__ == "__main__":
    main()
