"""lg-1-1: un expediente vivo con diffs de estado por nodo."""

from __future__ import annotations

import time
from typing import Literal, TypedDict

from langgraph.graph import END, START, StateGraph

from ..common.capture import deterministic_identity, save_capture
from ..common.cli import parser_for
from ..common.data import by_id
from ._output import frozen_command, terminal_outputs


LESSON = "lg-1-1"
MODULE = "langgraph_agents_course.s01_graph_contract.lg_1_1"


class CaseState(TypedDict, total=False):
    """Contrato visible del expediente; los nodos devuelven updates parciales."""

    case_id: str
    shipment: dict
    sla_breached: bool
    priority: Literal["normal", "high"]
    next_action: str
    status: str


def load_case(state: CaseState) -> CaseState:
    shipment = by_id("shipments.json", "case_id", state["case_id"])
    return {"shipment": shipment, "status": "loaded"}


def assess_sla(state: CaseState) -> CaseState:
    breached = state["shipment"]["delay_hours"] > state["shipment"]["sla_hours"]
    return {
        "sla_breached": breached,
        "priority": "high" if breached else "normal",
        "status": "assessed",
    }


def route_after_assessment(state: CaseState) -> Literal["breach", "on_time"]:
    return "breach" if state["sla_breached"] else "on_time"


def open_exception(_: CaseState) -> CaseState:
    return {"next_action": "request_human_review", "status": "triaged"}


def monitor(_: CaseState) -> CaseState:
    return {"next_action": "monitor", "status": "triaged"}


def build_graph():
    builder = StateGraph(CaseState)
    builder.add_node("load_case", load_case)
    builder.add_node("assess_sla", assess_sla)
    builder.add_node("open_exception", open_exception)
    builder.add_node("monitor", monitor)
    builder.add_edge(START, "load_case")
    builder.add_edge("load_case", "assess_sla")
    builder.add_conditional_edges(
        "assess_sla",
        route_after_assessment,
        {"breach": "open_exception", "on_time": "monitor"},
    )
    builder.add_edge("open_exception", END)
    builder.add_edge("monitor", END)
    return builder.compile()


def run_demo() -> tuple[dict, list[dict]]:
    final: CaseState = {}
    events: list[dict] = []
    for part in build_graph().stream(
        {"case_id": "MX-2048", "status": "new"},
        stream_mode=["updates", "values"],
        version="v2",
    ):
        if part["type"] == "values":
            final = part["data"]
            continue
        for node, update in part["data"].items():
            events.append(
                {
                    "sequence": len(events) + 1,
                    "type": "state_diff",
                    "node": node,
                    "update": update,
                }
            )

    result = {
        "case_id": final["case_id"],
        "final_state": final,
        "node_sequence": [event["node"] for event in events],
        "state_diffs": events,
        "key_values": {
            "priority": final["priority"],
            "delay_hours": final["shipment"]["delay_hours"],
            "sla_hours": final["shipment"]["sla_hours"],
            "next_action": final["next_action"],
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
        data_files=("shipments.json",),
        stdout_text=stdout,
        ansi_text=ansi,
    )


if __name__ == "__main__":
    main()
