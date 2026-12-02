from langchain.messages import AIMessage, ToolMessage
from langgraph.errors import GraphRecursionError

from langgraph_agents_course.s02_core.lg_2_1 import run_demo as run_reducers
from langgraph_agents_course.s02_core.lg_2_2 import run_demo as run_routing
from langgraph_agents_course.s02_core.lg_2_3 import build_graph as build_react_graph
from langgraph_agents_course.s02_core.lg_2_4 import run_demo as run_sqlite
from langgraph_agents_course.s02_core.lg_2_5 import run_demo as run_stream
from langgraph_agents_course.s02_core.lg_2_6 import run_demo as run_failures


def test_reducer_preserves_both_parallel_updates():
    result, _ = run_reducers()

    assert {event["source"] for event in result["reducer_events"]} == {
        "carrier",
        "warehouse",
    }
    assert len(result["naive_overwrite_events"]) == 1
    assert result["lost_by_naive_overwrite"] == 1
    assert result["associativity_check"] is True


def test_fixed_conditional_and_command_routes_terminate():
    result, _ = run_routing()

    assert result["on_time_resolution"]["route"] == "resolved"
    assert result["finite_recheck_cycle"]["checks"] == 2
    assert result["finite_recheck_cycle"]["route"] == "resolved"
    assert result["sla_escalation"]["route"] == "escalated"


def test_manual_react_executes_real_tools_with_a_test_fake_model():
    calls = 0

    def fake_model(messages):
        nonlocal calls
        calls += 1
        if not any(isinstance(message, ToolMessage) for message in messages):
            return AIMessage(
                content="",
                tool_calls=[
                    {
                        "name": "consultar_tracking",
                        "args": {"shipment_id": "SHP-2048"},
                        "id": "tracking-1",
                        "type": "tool_call",
                    },
                    {
                        "name": "consultar_factura",
                        "args": {"invoice_id": "INV-7781"},
                        "id": "invoice-1",
                        "type": "tool_call",
                    },
                ],
            )
        return AIMessage(content="Escalar a aprobación humana; no ejecutar reembolso.")

    final = build_react_graph(fake_model).invoke({"messages": []})
    tool_results = [
        message for message in final["messages"] if isinstance(message, ToolMessage)
    ]

    assert calls == 2
    assert {message.name for message in tool_results} == {
        "consultar_tracking",
        "consultar_factura",
    }
    assert "aprobación humana" in final["messages"][-1].content


def test_sqlite_survives_a_real_process_boundary(tmp_path):
    result, _ = run_sqlite(tmp_path / "checkpoints.sqlite")

    assert result["process_boundary_verified"] is True
    assert result["key_values"]["visits_before_restart"] == 1
    assert result["key_values"]["visits_recovered"] == 1
    assert result["key_values"]["visits_after_restart"] == 2


def test_stream_v2_keeps_typed_order_and_namespaces():
    result, events = run_stream()

    assert result["key_values"]["custom_events"] == 2
    assert result["key_values"]["update_events"] == 2
    assert result["key_values"]["message_events"] == 0
    assert [event["sequence"] for event in events] == list(
        range(1, len(events) + 1)
    )
    assert all("namespace" in event and "data" in event for event in events)


def test_retry_recovers_and_recursion_error_remains_visible():
    result, _ = run_failures()

    assert result["transient_failure"]["attempts_observed"] == 3
    assert result["transient_failure"]["final_state"]["status"] == "delayed"
    assert result["infinite_cycle"]["error_type"] == GraphRecursionError.__name__
    assert result["infinite_cycle"]["error_hidden"] is False
