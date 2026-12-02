from langgraph_agents_course.s01_graph_contract.lg_1_1 import run_demo


def test_mx_2048_preserves_contract_and_node_diffs():
    result, events = run_demo()

    assert result["case_id"] == "MX-2048"
    assert result["final_state"]["sla_breached"] is True
    assert result["final_state"]["next_action"] == "request_human_review"
    assert result["node_sequence"] == [
        "load_case",
        "assess_sla",
        "open_exception",
    ]
    assert all(event["type"] == "state_diff" for event in events)
