from __future__ import annotations

from langgraph_agents_course.s05_patterns.lg_5_2 import _approved, _evaluation
from langgraph_agents_course.s06_multi_agent.lg_6_2 import specialist_context
from langgraph_agents_course.s06_multi_agent.lg_6_5 import (
    call_specialist_with_fallback,
    detect_delegation_cycle,
    enforce_context_contract,
)
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.store.memory import InMemoryStore

from langgraph_agents_course.s07_production.lg_7_1 import build_graph


def test_evaluator_usa_criterios_observables() -> None:
    evaluation = _evaluation(
        {
            "facts_ok": True,
            "tone_ok": True,
            "no_refund_promise": True,
            "feedback": "Cumple los tres criterios.",
        }
    )
    assert _approved(evaluation) is True


def test_especialistas_reciben_contexto_acotado() -> None:
    tracking = specialist_context("tracking", "MX-2048")
    billing = specialist_context("billing", "MX-2048")
    assert set(tracking) == {
        "shipment_id", "status", "delay_hours", "sla_hours", "last_scan"
    }
    assert set(billing) == {
        "invoice_id",
        "status",
        "refund_requested_usd",
        "approval_status",
    }


def test_invariantes_de_fallo_son_visibles() -> None:
    route = ["triage", "billing", "triage"]
    assert detect_delegation_cycle(route)["status"] == "escalated"
    payload = {"case_id": "MX-2048", "private_notes": "no compartir"}
    assert enforce_context_contract(payload)["removed_keys"] == ["private_notes"]
    assert call_specialist_with_fallback(fail=True)["status"] == "escalated"


def test_efecto_postgres_es_idempotente_sin_necesitar_servidor() -> None:
    store = InMemoryStore()
    graph = build_graph(InMemorySaver(), store)
    config = {"configurable": {"thread_id": "test-idempotency"}}
    initial = {
        "case_id": "MX-2048",
        "invoice_id": "INV-7781",
        "operation_id": "test-operation",
        "amount_usd": 1850,
        "audit": [],
    }
    graph.invoke(initial, config)
    first = graph.invoke(None, config)
    assert first["effect_created"] is True
    replay = graph.invoke(initial, {"configurable": {"thread_id": "test-replay"}})
    replay = graph.invoke(None, {"configurable": {"thread_id": "test-replay"}})
    assert replay["effect_created"] is False
    assert replay["status"] == "duplicate_prevented"
