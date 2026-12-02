"""lg-3-2: inspeccionar, corregir y continuar un estado auditable."""

from __future__ import annotations

import operator
import time
from typing import Annotated, TypedDict

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt

from ..common.capture import cli_command, deterministic_identity, save_capture
from ..common.cli import parser_for


LESSON = "lg-3-2"
MODULE = "langgraph_agents_course.s03_human_in_the_loop.lg_3_2"


class ReviewState(TypedDict, total=False):
    case_id: str
    invoice_id: str
    refund_usd: int
    decision: str
    status: str
    audit: Annotated[list[dict], operator.add]


def calculate(state: ReviewState) -> dict:
    return {
        "status": "calculated",
        "audit": [
            {
                "event": "amount_loaded",
                "amount_usd": state["refund_usd"],
                "source": "operator_input",
            }
        ],
    }


def review(state: ReviewState) -> dict:
    response = interrupt(
        {
            "action": "review_refund",
            "case_id": state["case_id"],
            "amount_usd": state["refund_usd"],
        }
    )
    decision = response["decision"] if isinstance(response, dict) else str(response)
    return {
        "decision": decision,
        "audit": [{"event": "human_decision", "decision": decision}],
    }


def finalize(state: ReviewState) -> dict:
    return {
        "status": "approved" if state["decision"] == "approve" else "rejected",
        "audit": [
            {
                "event": "workflow_completed",
                "amount_usd": state["refund_usd"],
            }
        ],
    }


def build_graph():
    builder = StateGraph(ReviewState)
    builder.add_node("calculate", calculate)
    builder.add_node("review", review)
    builder.add_node("finalize", finalize)
    builder.add_edge(START, "calculate")
    builder.add_edge("calculate", "review")
    builder.add_edge("review", "finalize")
    builder.add_edge("finalize", END)
    return builder.compile(checkpointer=InMemorySaver())


def _snapshot_view(snapshot) -> dict:
    return {
        "checkpoint_id": snapshot.config["configurable"]["checkpoint_id"],
        "refund_usd": snapshot.values.get("refund_usd"),
        "status": snapshot.values.get("status"),
        "next": list(snapshot.next),
        "metadata_source": snapshot.metadata.get("source"),
        "metadata_step": snapshot.metadata.get("step"),
    }


def run_demo() -> tuple[dict, list[dict]]:
    graph = build_graph()
    config = {"configurable": {"thread_id": "MX-2048-manual-review"}}
    graph.invoke(
        {
            "case_id": "MX-2048",
            "invoice_id": "INV-7781",
            "refund_usd": 2500,
            "audit": [],
        },
        config,
    )
    before = graph.get_state(config)
    corrected_config = graph.update_state(
        config,
        {
            "refund_usd": 1850,
            "audit": [
                {
                    "event": "manual_correction",
                    "field": "refund_usd",
                    "from": 2500,
                    "to": 1850,
                    "reason": "invoice_INV-7781",
                }
            ],
        },
        as_node="calculate",
    )
    after = graph.get_state(corrected_config)
    final = graph.invoke(Command(resume={"decision": "approve"}), corrected_config)
    history = list(graph.get_state_history(config))
    history_view = [_snapshot_view(snapshot) for snapshot in history]
    events = [
        {"type": "snapshot", "stage": "before_update", **_snapshot_view(before)},
        {"type": "update_state", "stage": "after_update", **_snapshot_view(after)},
        {
            "type": "resume",
            "decision": "approve",
            "refund_usd": final["refund_usd"],
            "status": final["status"],
        },
    ]
    result = {
        "thread_id": config["configurable"]["thread_id"],
        "snapshot_before": _snapshot_view(before),
        "snapshot_after": _snapshot_view(after),
        "final_state": final,
        "history": history_view,
        "manual_update_checkpoint": corrected_config["configurable"]["checkpoint_id"],
        "key_values": {
            "amount_before_usd": before.values["refund_usd"],
            "amount_after_usd": after.values["refund_usd"],
            "final_status": final["status"],
            "history_entries": len(history),
            "manual_correction_events": sum(
                item.get("event") == "manual_correction" for item in final["audit"]
            ),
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
        data_files=("invoices.json",),
    )


if __name__ == "__main__":
    main()
