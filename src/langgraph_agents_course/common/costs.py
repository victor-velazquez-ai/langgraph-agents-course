from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .models import Provider, usage_from_message


@dataclass
class CostLedger:
    """Contador observable; nunca inicia una llamada fuera del presupuesto."""

    provider: Provider
    max_cost_usd: float
    calls: list[dict[str, Any]] = field(default_factory=list)

    def before_call(self, prompt: str, *, max_output_tokens: int = 512) -> None:
        estimated_input = max(1, len(prompt) // 3)
        estimated = self._price(estimated_input, max_output_tokens)
        if self.total_cost_usd + estimated > self.max_cost_usd:
            raise RuntimeError(
                f"La siguiente llamada puede exceder el presupuesto de "
                f"USD {self.max_cost_usd:.4f}"
            )

    def record(self, message: Any, *, label: str) -> dict[str, Any]:
        usage = usage_from_message(message)
        metadata = getattr(message, "response_metadata", {}) or {}
        entry = {
            **usage,
            "label": label,
            "cost_usd": self._price(
                usage["input_tokens"], usage["output_tokens"]
            ),
        }
        if self.provider == "claude-sub":
            # Es un dato del harness de Claude Code, no precio de Anthropic API.
            entry["claude_code_reported_cost_usd"] = metadata.get("total_cost_usd")
            entry["narratable_as_api_cost"] = False
        self.calls.append(entry)
        return entry

    def _price(self, input_tokens: int, output_tokens: int) -> float:
        if self.provider in {"ollama", "claude-sub"}:
            return 0.0
        return input_tokens * 0.10 / 1_000_000 + output_tokens * 0.50 / 1_000_000

    @property
    def total_cost_usd(self) -> float:
        return round(sum(call["cost_usd"] for call in self.calls), 8)

    def as_dict(self) -> dict[str, Any]:
        billing_basis = {
            "anthropic": "anthropic_api",
            "openai": "openai_api",
            "ollama": "local_no_api_charge",
            "claude-sub": "claude_code_subscription",
        }[self.provider]
        return {
            "provider": self.provider,
            "billing_basis": billing_basis,
            "api_pricing_applicable": self.provider in {"anthropic", "openai"},
            "pricing_usd_per_million_tokens": (
                {"input": 0.10, "output": 0.50}
                if self.provider in {"anthropic", "openai"}
                else None
            ),
            "claude_sub_warning": (
                "Tokens, cache, costo y latencia vienen de Claude Code; "
                "no son métricas de la API."
                if self.provider == "claude-sub"
                else None
            ),
            "max_cost_usd": self.max_cost_usd,
            "calls": self.calls,
            "call_count": len(self.calls),
            "total_cost_usd": self.total_cost_usd,
        }

