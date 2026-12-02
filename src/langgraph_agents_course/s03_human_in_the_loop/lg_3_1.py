"""lg-3-1: pausar un reembolso y reanudarlo con decisión humana."""

from __future__ import annotations

import operator
import time
from typing import Annotated, TypedDict

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt

from ..common.capture import cli_command, deterministic_identity, save_capture
from ..common.cli import parser_for
from ..common.data import by_id


LESSON = "lg-3-1"
MODULE = "langgraph_agents_course.s03_human_in_the_loop.lg_3_1"


class RefundState(TypedDict, total=False):
    case_id: str
    invoice_id: str
    refund_usd: int
    idempotency_key: str
    decision: str
    status: str
    effect_executed: bool
    audit: Annotated[list[dict], operator.add]


class RefundLedger:
    """Ledger local ficticio: registra intentos y deduplica efectos."""

    def __init__(self) -> None:
        self.pending: dict[str, dict] = {}
        self.refunds: dict[str, dict] = {}
        self.prepare_attempts: dict[str, int] = {}

    def prepare(self, key: str, *, invoice_id: str, amount: int) -> bool:
        self.prepare_attempts[key] = self.prepare_attempts.get(key, 0) + 1
        created = key not in self.pending
        self.pending.setdefault(
            key,
            {"invoice_id": invoice_id, "amount_usd": amount, "status": "pending"},
        )
        return created

    def apply(self, key: str, *, invoice_id: str, amount: int) -> bool:
        if key in self.refunds:
            return False
        self.refunds[key] = {
            "invoice_id": invoice_id,
            "amount_usd": amount,
            "status": "applied",
        }
        self.pending[key]["status"] = "applied"
        return True

    def reject(self, key: str) -> None:
        self.pending[key]["status"] = "rejected"


def build_graph(ledger: RefundLedger):
    def request_approval(state: RefundState) -> dict:
        # Este nodo vuelve a comenzar tras resume. prepare() debe ser idempotente.
        created = ledger.prepare(
            state["idempotency_key"],
            invoice_id=state["invoice_id"],
            amount=state["refund_usd"],
        )
        response = interrupt(
            {
                "action": "approve_refund",
                "case_id": state["case_id"],
                "invoice_id": state["invoice_id"],
                "amount_usd": state["refund_usd"],
            }
        )
        decision = response["decision"] if isinstance(response, dict) else str(response)
        return {
            "decision": decision,
            "audit": [
                {
                    "event": "human_decision",
                    "decision": decision,
                    "pending_record_created": created,
                }
            ],
        }

    def route(state: RefundState) -> str:
        return "apply_refund" if state["decision"] == "approve" else "reject_refund"

    def apply_refund(state: RefundState) -> dict:
        executed = ledger.apply(
            state["idempotency_key"],
            invoice_id=state["invoice_id"],
            amount=state["refund_usd"],
        )
        return {
            "status": "refunded",
            "effect_executed": executed,
            "audit": [{"event": "refund_effect", "executed": executed}],
        }

    def reject_refund(state: RefundState) -> dict:
        ledger.reject(state["idempotency_key"])
        return {
            "status": "rejected",
            "effect_executed": False,
            "audit": [{"event": "refund_rejected", "executed": False}],
        }

    builder = StateGraph(RefundState)
    builder.add_node("request_approval", request_approval)
    builder.add_node("apply_refund", apply_refund)
    builder.add_node("reject_refund", reject_refund)
    builder.add_edge(START, "request_approval")
    builder.add_conditional_edges(
        "request_approval",
        route,
        {"apply_refund": "apply_refund", "reject_refund": "reject_refund"},
    )
    builder.add_edge("apply_refund", END)
    builder.add_edge("reject_refund", END)
    return builder.compile(checkpointer=InMemorySaver())


def _run_scenario(
    graph, ledger: RefundLedger, *, thread_id: str, decision: str
) -> tuple[dict, list[dict]]:
    invoice = by_id("invoices.json", "invoice_id", "INV-7781")
    config = {"configurable": {"thread_id": thread_id}}
    initial = {
        "case_id": "MX-2048",
        "invoice_id": invoice["invoice_id"],
        "refund_usd": invoice["refund_requested_usd"],
        "idempotency_key": f"refund-{thread_id}",
        "status": "awaiting_approval",
        "audit": [],
    }
    paused = graph.invoke(initial, config)
    snapshot = graph.get_state(config)
    interrupt_values = [item.value for item in paused.get("__interrupt__", [])]
    key = initial["idempotency_key"]
    events = [
        {
            "type": "interrupt",
            "thread_id": thread_id,
            "payload": interrupt_values,
            "next": list(snapshot.next),
            "refunds_before_resume": len(ledger.refunds),
        }
    ]
    final = graph.invoke(Command(resume={"decision": decision}), config)
    events.append(
        {
            "type": "resume",
            "thread_id": thread_id,
            "decision": decision,
            "status": final["status"],
            "effect_executed": final["effect_executed"],
        }
    )
    graph.invoke(Command(resume={"decision": decision}), config)
    events.append(
        {
            "type": "duplicate_resume",
            "thread_id": thread_id,
            "decision": decision,
            "refund_records_after_duplicate": int(key in ledger.refunds),
        }
    )
    return {
        "thread_id": thread_id,
        "decision": decision,
        "interrupt": interrupt_values,
        "pending_before_resume": snapshot.values["status"],
        "final_status": final["status"],
        "effect_executed": final["effect_executed"],
        "node_restarts": ledger.prepare_attempts[key],
        "pending_records": int(key in ledger.pending),
        "refund_records": int(key in ledger.refunds),
        "duplicate_resume_effects": int(key in ledger.refunds),
        "audit": final["audit"],
    }, events


def run_demo() -> tuple[dict, list[dict]]:
    ledger = RefundLedger()
    graph = build_graph(ledger)
    approved, approved_events = _run_scenario(
        graph, ledger, thread_id="MX-2048-approve", decision="approve"
    )
    rejected, rejected_events = _run_scenario(
        graph, ledger, thread_id="MX-2048-reject", decision="reject"
    )
    result = {
        "case_id": "MX-2048",
        "amount_usd": 1850,
        "approved": approved,
        "rejected": rejected,
        "ledger": {
            "pending": ledger.pending,
            "refunds": ledger.refunds,
            "effect_count": len(ledger.refunds),
        },
        "key_values": {
            "amount_usd": 1850,
            "approved_effects": approved["refund_records"],
            "rejected_effects": rejected["refund_records"],
            "approval_node_runs": approved["node_restarts"],
            "ledger_effect_count": len(ledger.refunds),
        },
    }
    return result, approved_events + rejected_events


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
