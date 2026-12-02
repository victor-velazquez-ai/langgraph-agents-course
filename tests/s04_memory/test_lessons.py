from __future__ import annotations

from tests.fakes import fake_chat_model

from langgraph_agents_course.s04_memory.lg_4_1 import run_demo as run_store_demo
from langgraph_agents_course.s04_memory.lg_4_2 import summarize_history


def test_store_shares_within_customer_and_isolates_other_customer() -> None:
    result, _ = run_store_demo()
    assert result["customer_c104_thread_1"]["channel"] == "whatsapp"
    assert result["customer_c104_thread_2"]["channel"] == "whatsapp"
    assert result["customer_c104_thread_2"]["memory_found"] is True
    assert result["customer_c207_thread_1"]["memory_found"] is False
    assert result["customer_c104_thread_2"]["provenance"]["source"] == (
        "case:MX-2048"
    )


def test_summarization_uses_observable_threshold_and_checks_facts() -> None:
    summary = (
        "Caso MX-2048, envío SHP-2048, cliente C-104, factura INV-7781; "
        "retraso 31 horas, SLA 18 horas, solicitud USD 1850, canal email y "
        "reembolso no autorizado."
    )
    model = fake_chat_model(summary)
    result, _, _, cost = summarize_history(
        model,
        provider="ollama",
        max_cost_usd=0.25,
    )
    assert result["key_values"]["messages_before"] == 12
    assert result["key_values"]["messages_after"] == 4
    assert result["verification"]["matches_canonical_source"] is True
    assert cost["call_count"] == 1
