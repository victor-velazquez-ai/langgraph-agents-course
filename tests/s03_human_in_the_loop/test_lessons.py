from __future__ import annotations

from langgraph_agents_course.s03_human_in_the_loop.lg_3_1 import (
    run_demo as run_interrupt_demo,
)
from langgraph_agents_course.s03_human_in_the_loop.lg_3_2 import (
    run_demo as run_update_demo,
)
from langgraph_agents_course.s03_human_in_the_loop.lg_3_3 import (
    run_demo as run_time_travel_demo,
)


def test_interrupt_requires_resume_and_effect_is_idempotent() -> None:
    result, events = run_interrupt_demo()
    assert result["approved"]["node_restarts"] == 2
    assert result["approved"]["refund_records"] == 1
    assert result["approved"]["duplicate_resume_effects"] == 1
    assert result["rejected"]["refund_records"] == 0
    assert result["ledger"]["effect_count"] == 1
    assert [event["type"] for event in events].count("interrupt") == 2


def test_update_state_creates_auditable_correction() -> None:
    result, _ = run_update_demo()
    assert result["snapshot_before"]["refund_usd"] == 2500
    assert result["snapshot_after"]["refund_usd"] == 1850
    assert result["final_state"]["status"] == "approved"
    assert any(
        event["event"] == "manual_correction"
        for event in result["final_state"]["audit"]
    )
    assert result["key_values"]["history_entries"] >= 5


def test_replay_and_fork_preserve_history_and_deduplicate_effect() -> None:
    result, _ = run_time_travel_demo()
    assert result["original"]["selected_carrier"] == "Northstar Freight"
    assert result["replay"]["selected_carrier"] == "Northstar Freight"
    assert result["fork"]["selected_carrier"] == "Blue Mesa Parcel"
    assert result["replay"]["effect_status"] == "deduplicated"
    assert result["fork"]["effect_status"] == "deduplicated"
    assert result["key_values"]["external_effect_count"] == 1
