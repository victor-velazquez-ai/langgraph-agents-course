from __future__ import annotations

from typing import Any

from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage
from langchain_core.messages import ToolMessage

from langgraph_agents_course.common.costs import CostLedger
from langgraph_agents_course.s06_multi_agent.lg_6_1 import (
    facts_for_case,
    verify_answer,
)
from langgraph_agents_course.s06_multi_agent.lg_6_2 import (
    run_demo as run_supervisor,
    specialist_contexts,
)
from langgraph_agents_course.s06_multi_agent.lg_6_3 import (
    handoff_command,
    run_demo as run_handoff,
)
from langgraph_agents_course.s06_multi_agent.lg_6_4 import run_demo as run_hierarchy
from langgraph_agents_course.s06_multi_agent.lg_6_5 import (
    call_specialist_with_fallback,
    detect_delegation_cycle,
    enforce_context_contract,
    run_demo as run_failures,
)
from tests.fakes import fake_chat_model


class ToolCallingFake(GenericFakeChatModel):
    """Fake de test que conserva la secuencia al ligar tools."""

    def bind_tools(self, tools: Any, **kwargs: Any) -> "ToolCallingFake":
        return self


def test_cost_comparison_uses_verifiable_fields() -> None:
    facts = facts_for_case("MX-2048")
    verified = verify_answer({
        "late": True, "invoice_status": "paid", "needs_human_approval": True
    }, facts)
    assert verified == {
        "checks": {
            "late": True,
            "invoice_status": True,
            "needs_human_approval": True,
        },
        "passed": 3,
        "total": 3,
    }


def test_specialists_receive_only_owned_context() -> None:
    contexts = specialist_contexts()
    assert "refund_requested_usd" not in contexts["tracking"]
    assert "last_scan" not in contexts["billing"]
    assert set(contexts["communication"]) == {
        "customer_id", "preferred_channel", "language", "case_status"
    }


def test_supervisor_executes_three_real_tool_steps() -> None:
    supervisor = ToolCallingFake(messages=iter([
        AIMessage("", tool_calls=[{
            "name": "tracking_specialist", "args": {"case_id": "MX-2048"},
            "id": "call-tracking",
        }]),
        AIMessage("", tool_calls=[{
            "name": "billing_specialist", "args": {"case_id": "MX-2048"},
            "id": "call-billing",
        }]),
        AIMessage("", tool_calls=[{
            "name": "communication_specialist", "args": {"case_id": "MX-2048"},
            "id": "call-communication",
        }]),
        AIMessage("Siguiente paso: revisión humana y actualización al cliente."),
    ]))
    models = {
        "supervisor": supervisor,
        "tracking": fake_chat_model("Envío retrasado sobre SLA."),
        "billing": fake_chat_model("Solicitud pendiente de aprobación."),
        "communication": fake_chat_model("Contactar por email sin prometer reembolso."),
    }
    result, _, _ = run_supervisor(models, CostLedger("openai", 0.25))
    assert result["key_values"]["all_specialists_called"] is True
    assert result["key_values"]["delegation_count"] == 3
    assert len(result["supervisor_tool_calls"]) == 3


def test_handoff_correlates_tool_message() -> None:
    command = handoff_command("call-42")
    message = command.update["messages"][0]
    assert command.graph == command.PARENT
    assert command.goto == "billing"
    assert command.update["active_agent"] == "billing"
    assert isinstance(message, ToolMessage)
    assert message.tool_call_id == "call-42"


def test_handoff_persists_billing_across_two_turns() -> None:
    model = fake_chat_model(
        "La solicitud sigue pendiente de aprobación humana.",
        "El reembolso todavía no ha sido aprobado.",
    )
    result, _, _ = run_handoff(
        model,
        CostLedger("ollama", 0.25),
        subscription_dispatch=True,
    )
    assert result["key_values"]["active_agent_after_turn_1"] == "billing"
    assert result["key_values"]["active_agent_after_turn_2"] == "billing"
    assert result["key_values"]["tool_message_correlated"] is True


def test_handoff_model_tool_call_persists_valid_history() -> None:
    model = ToolCallingFake(messages=iter([
        AIMessage("", tool_calls=[{
            "name": "transfer_to_billing", "args": {}, "id": "handoff-real",
        }]),
        AIMessage("La solicitud sigue pendiente de aprobación humana."),
        AIMessage("El reembolso todavía no ha sido aprobado."),
    ]))
    result, _, _ = run_handoff(
        model,
        CostLedger("ollama", 0.25),
        subscription_billing_context=True,
    )
    assert result["execution_mode"] == "model_tool_call"
    assert result["key_values"]["tool_message_correlated"] is True
    assert result["key_values"]["handoff_tool_call_id"] == "handoff-real"


def test_subgraph_does_not_leak_private_state() -> None:
    model = fake_chat_model(
        '{"recommendation":"human_review","reason":"monto sobre el umbral"}'
    )
    result, _, _ = run_hierarchy(model, CostLedger("ollama", 0.25))
    assert result["leaked_private_keys"] == []
    assert result["key_values"]["operations_status"].startswith(
        "pending_human_review"
    )


def test_failure_invariants_have_visible_exits() -> None:
    circular = detect_delegation_cycle(["supervisor", "a", "b", "a"])
    payload = enforce_context_contract({
        "case_id": "MX-2048", "private_notes": "no compartir"
    })
    unavailable = call_specialist_with_fallback(fail=True)
    assert circular["status"] == "escalated"
    assert payload["status"] == "degraded"
    assert unavailable["status"] == "escalated"


def test_mixed_failure_demo_uses_real_model_slot_only_for_delegation() -> None:
    model = fake_chat_model(
        '{"specialist":"billing","reason":"el caso trata de reembolso"}'
    )
    result, _, _ = run_failures(model, CostLedger("ollama", 0.25))
    assert result["key_values"]["real_specialist"] == "billing"
    assert result["key_values"]["silent_successes"] == 0
