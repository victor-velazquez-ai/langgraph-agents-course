from langgraph.errors import GraphRecursionError

from langgraph_agents_course.s01_graph_contract.lg_1_1 import run_demo as run_lg_1_1
from langgraph_agents_course.s02_core.lg_2_1 import run_demo as run_lg_2_1
from langgraph_agents_course.s02_core.lg_2_2 import run_demo as run_lg_2_2
from langgraph_agents_course.s02_core.lg_2_6 import (
    FlakyTrackingLookup,
    build_infinite_graph,
    build_retry_graph,
    run_demo as run_lg_2_6,
)


def test_lg_1_1_exposes_node_diffs() -> None:
    result, events = run_lg_1_1()
    assert result["node_sequence"] == ["load_case", "assess_sla", "open_exception"]
    assert [event["sequence"] for event in events] == [1, 2, 3]
    assert result["key_values"]["priority"] == "high"


def test_lg_2_1_reducer_preserves_both_writes() -> None:
    result, _ = run_lg_2_1()
    assert len(result["reducer_events"]) == 2
    assert result["lost_by_naive_overwrite"] == 1


def test_lg_2_2_shows_three_control_mechanisms() -> None:
    result, _ = run_lg_2_2()
    assert result["finite_recheck_cycle"]["checks"] == 2
    assert result["sla_escalation"]["route"] == "escalated"
    assert result["on_time_resolution"]["route"] == "resolved"
    assert set(result["control_contract"]) == {
        "fixed_edge", "conditional_edge", "command"
    }


def test_retry_and_recursion_guards_are_distinct() -> None:
    lookup = FlakyTrackingLookup(failures_before_success=2)
    graph = build_retry_graph(lookup, max_attempts=3)
    assert graph.invoke({"shipment_id": "SHP-2048"})["status"] == "delayed"
    assert lookup.attempts == 3
    observed_steps: list[int] = []
    try:
        build_infinite_graph(observed_steps).invoke(
            {"steps": 0}, {"recursion_limit": 3}
        )
    except GraphRecursionError:
        pass
    else:
        raise AssertionError("El ciclo infinito no fue cortado")
    result, _ = run_lg_2_6()
    assert result["infinite_cycle"]["error_type"] == "GraphRecursionError"
