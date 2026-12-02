from __future__ import annotations

from langgraph.store.memory import InMemoryStore

from exercises.section_04.memory_contract import (
    missing_canonical_facts,
    recall_channel,
    remember_channel,
)
from langgraph_agents_course.s04_memory.lg_4_1 import run_demo
from langgraph_agents_course.s04_memory.lg_4_2 import summarize_history
from tests.fakes import fake_chat_model


def test_namespaces_share_only_with_the_same_customer() -> None:
    store = InMemoryStore()
    remember_channel(
        store,
        customer_id="C-104",
        channel="email",
        source="case:MX-2048",
    )
    assert recall_channel(store, customer_id="C-104") == {
        "channel": "email",
        "source": "case:MX-2048",
    }
    assert recall_channel(store, customer_id="C-207") is None


def test_summary_contract_reports_missing_canonical_fact() -> None:
    facts = {"case_id": "MX-2048", "refund_usd": 1850, "channel": "email"}
    complete = "MX-2048 solicita USD 1850; canal email."
    incomplete = "MX-2048 usa email."
    assert missing_canonical_facts(complete, facts) == []
    assert missing_canonical_facts(incomplete, facts) == ["refund_usd"]


def test_demo_isolates_another_customer() -> None:
    result, _ = run_demo()
    assert result["key_values"]["shared_across_threads"] is True
    assert result["key_values"]["other_customer_memory_found"] is False


def test_summarization_middleware_with_deterministic_fake() -> None:
    model = fake_chat_model(
        "Caso MX-2048, envío SHP-2048, cliente C-104 y factura INV-7781. "
        "Retraso 31 horas, SLA 18 horas, USD 1850, canal email. "
        "El reembolso NO está autorizado."
    )
    result, events, _, cost = summarize_history(
        model, provider="ollama", max_cost_usd=0.25
    )
    assert result["verification"]["matches_canonical_source"] is True
    assert result["key_values"]["messages_before"] == 12
    assert result["key_values"]["messages_after"] == 4
    assert events[0]["activated"] is True
    assert cost["call_count"] == 1
