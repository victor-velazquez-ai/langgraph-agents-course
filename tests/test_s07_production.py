from __future__ import annotations

from langgraph_agents_course.common.costs import CostLedger
from langgraph_agents_course.s07_production.lg_7_2 import run_demo
from tests.fakes import fake_chat_model


def test_capstone_keeps_refund_behind_human_approval() -> None:
    model = fake_chat_model(
        '{"priority":"high","recommendation":"request_human_approval",'
        '"customer_message":"La solicitud está en revisión."}'
    )
    result, events, _ = run_demo(model, CostLedger("ollama", 0.25))
    assert result["key_values"]["status"] == "pending_human_approval"
    assert result["key_values"]["approval_required"] is True
    assert result["key_values"]["langgraph_dev_is_production"] is False
    assert any(
        event["type"] == "updates" and "policy" in event["data"]
        for event in events
    )
