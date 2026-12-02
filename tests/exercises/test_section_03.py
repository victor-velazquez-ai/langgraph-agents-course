from __future__ import annotations

from langgraph.types import Command

from exercises.section_03.refund_workflow import ExerciseLedger, build_refund_graph
from langgraph_agents_course.s03_human_in_the_loop.lg_3_1 import run_demo as hitl_demo
from langgraph_agents_course.s03_human_in_the_loop.lg_3_2 import run_demo as correction_demo
from langgraph_agents_course.s03_human_in_the_loop.lg_3_3 import run_demo as travel_demo


def _start(graph, thread_id: str, amount: int = 1850) -> dict:
    config = {"configurable": {"thread_id": thread_id}}
    paused = graph.invoke(
        {
            "refund_usd": amount,
            "idempotency_key": f"refund-{thread_id}",
            "status": "awaiting_approval",
        },
        config,
    )
    assert "__interrupt__" in paused
    return config


def test_approve_is_idempotent_across_duplicate_resume() -> None:
    ledger = ExerciseLedger()
    graph = build_refund_graph(ledger)
    config = _start(graph, "approve")
    graph.invoke(Command(resume={"decision": "approve"}), config)
    graph.invoke(Command(resume={"decision": "approve"}), config)
    assert ledger.effects == {"refund-approve": 1850}


def test_edit_requires_a_second_human_decision() -> None:
    ledger = ExerciseLedger()
    graph = build_refund_graph(ledger)
    config = _start(graph, "edit", amount=2500)
    paused_again = graph.invoke(
        Command(resume={"decision": "edit", "amount_usd": 1850}), config
    )
    assert "__interrupt__" in paused_again
    final = graph.invoke(Command(resume={"decision": "approve"}), config)
    assert final["refund_usd"] == 1850
    assert ledger.effects == {"refund-edit": 1850}


def test_reject_has_no_effect() -> None:
    ledger = ExerciseLedger()
    graph = build_refund_graph(ledger)
    config = _start(graph, "reject")
    final = graph.invoke(Command(resume={"decision": "reject"}), config)
    assert final["status"] == "rejected"
    assert ledger.effects == {}


def test_lesson_contracts_are_observable() -> None:
    hitl, _ = hitl_demo()
    correction, _ = correction_demo()
    travel, _ = travel_demo()
    assert hitl["key_values"]["approved_effects"] == 1
    assert hitl["key_values"]["rejected_effects"] == 0
    assert hitl["approved"]["duplicate_resume_effects"] == 1
    assert correction["key_values"]["amount_after_usd"] == 1850
    assert correction["key_values"]["manual_correction_events"] == 1
    assert travel["key_values"]["external_effect_count"] == 1
    assert travel["key_values"]["fork_carrier"] == "Blue Mesa Parcel"
