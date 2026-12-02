from __future__ import annotations

from langgraph_agents_course.common.costs import CostLedger
from langgraph_agents_course.s05_patterns.lg_5_1 import run_demo as run_orchestrator
from langgraph_agents_course.s05_patterns.lg_5_2 import run_demo as run_optimizer
from tests.fakes import fake_chat_model


def test_orchestrator_uses_three_send_workers_and_fans_in() -> None:
    model = fake_chat_model(
        '{"tasks":['
        '{"kind":"tracking","objective":"verificar demora"},'
        '{"kind":"billing","objective":"verificar factura"},'
        '{"kind":"communication","objective":"preparar canal"}'
        ']}'
    )
    result, events, _ = run_orchestrator(model, CostLedger("ollama", 0.25))
    assert result["key_values"]["fan_out"] == 3
    assert result["key_values"]["fan_in_outputs"] == 3
    assert result["key_values"]["worker_kinds"] == [
        "billing", "communication", "tracking"
    ]
    worker_updates = [
        event for event in events
        if event["type"] == "updates" and "worker" in event["data"]
    ]
    assert len(worker_updates) == 3


def test_optimizer_stops_after_second_evaluation() -> None:
    model = fake_chat_model(
        "Lamentamos el retraso. Su reembolso está confirmado.",
        '{"facts_ok":true,"tone_ok":true,"no_refund_promise":false,'
        '"feedback":"cambia confirmado por sujeto a aprobación"}',
        "Lamentamos el retraso. La solicitud está sujeta a aprobación humana.",
        '{"facts_ok":true,"tone_ok":true,"no_refund_promise":true,'
        '"feedback":"cumple"}',
    )
    result, _, _ = run_optimizer(model, CostLedger("ollama", 0.25))
    assert result["status"] == "approved"
    assert result["key_values"]["evaluation_rounds"] == 2
    assert len(result["drafts"]) == 2


def test_optimizer_degrades_instead_of_looping_forever() -> None:
    failed = (
        '{"facts_ok":false,"tone_ok":true,"no_refund_promise":true,'
        '"feedback":"falta el retraso"}'
    )
    model = fake_chat_model("Mensaje uno", failed, "Mensaje dos", failed)
    result, _, _ = run_optimizer(model, CostLedger("ollama", 0.25))
    assert result["status"] == "escalated_for_human_review"
    assert result["key_values"]["evaluation_rounds"] == 2
