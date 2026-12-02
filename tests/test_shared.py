from __future__ import annotations

import json
import time

import pytest
from langchain_core.messages import AIMessage

from langgraph_agents_course.common.capture import deterministic_identity, save_capture
from langgraph_agents_course.common.costs import CostLedger
from langgraph_agents_course.common.data import by_id
from langgraph_agents_course.common.models import (
    choose_provider,
    model_identity,
    usage_from_message,
)


def test_dataset_is_fictional_and_has_course_case() -> None:
    case = by_id("cases.json", "case_id", "MX-2048")
    shipment = by_id("shipments.json", "case_id", "MX-2048")
    assert case["risk"] == "high"
    assert shipment["delay_hours"] > shipment["sla_hours"]


def test_provider_validation(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    assert choose_provider() == "claude-sub"
    assert choose_provider("claude-sub") == "claude-sub"
    assert model_identity("claude-sub").adapter == "langchain-claude-agent-sdk"
    with pytest.raises(ValueError, match="Proveedor desconocido"):
        choose_provider("inventado")


def test_openai_is_second_provider_and_requires_environment_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    with pytest.raises(RuntimeError, match="OPENAI_API_KEY"):
        choose_provider("openai")
    monkeypatch.setenv("OPENAI_API_KEY", "test-only-not-a-real-key")
    assert choose_provider() == "openai"
    assert choose_provider("openai") == "openai"


def test_usage_is_normalized() -> None:
    message = AIMessage(
        "ok",
        usage_metadata={"input_tokens": 3, "output_tokens": 2, "total_tokens": 5},
    )
    assert usage_from_message(message) == {
        "input_tokens": 3,
        "output_tokens": 2,
        "total_tokens": 5,
    }


def test_claude_subscription_is_not_api_pricing() -> None:
    message = AIMessage(
        "ok",
        usage_metadata={"input_tokens": 30, "output_tokens": 2, "total_tokens": 32},
        response_metadata={"total_cost_usd": 0.003},
    )
    ledger = CostLedger("claude-sub", max_cost_usd=0.25)
    entry = ledger.record(message, label="smoke")
    payload = ledger.as_dict()
    assert entry["cost_usd"] == 0.0
    assert entry["claude_code_reported_cost_usd"] == 0.003
    assert payload["billing_basis"] == "claude_code_subscription"
    assert payload["api_pricing_applicable"] is False


def test_openai_luna_pricing_is_recorded_without_network() -> None:
    message = AIMessage(
        "ok",
        usage_metadata={"input_tokens": 10, "output_tokens": 4, "total_tokens": 14},
    )
    ledger = CostLedger("openai", max_cost_usd=0.25)
    entry = ledger.record(message, label="fixture")
    assert entry["cost_usd"] == pytest.approx(10 * 0.10 / 1_000_000 + 4 * 0.50 / 1_000_000)
    assert ledger.as_dict()["billing_basis"] == "openai_api"


def test_capture_contract(tmp_path) -> None:
    run = save_capture(
        capture_dir=tmp_path,
        lesson="lg-test",
        command="uv run python -m demo",
        result={"key_values": {"case_id": "MX-2048"}},
        events=[{"type": "update", "node": "triage"}],
        identity=deterministic_identity(),
        cost={"call_count": 0, "total_cost_usd": 0},
        started_at=time.perf_counter(),
        data_files=["cases.json"],
        ansi_text="\x1b[32mok\x1b[0m\n",
    )
    expected = {
        "command.txt",
        "stdout.txt",
        "events.jsonl",
        "run.json",
        "cost.json",
        "versions.txt",
        "terminal.ansi",
    }
    assert expected == {path.name for path in tmp_path.iterdir()}
    assert run["fictional_data"] is True
    assert json.loads((tmp_path / "run.json").read_text(encoding="utf-8"))[
        "lesson"
    ] == "lg-test"
