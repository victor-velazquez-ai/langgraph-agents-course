"""lg-4-2: resumir contexto y contrastarlo con la fuente canónica."""

from __future__ import annotations

import re
import time
from typing import Any

from langchain.agents.middleware import SummarizationMiddleware
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage
from langgraph.graph.message import add_messages
from langgraph.runtime import Runtime

from ..common.capture import cli_command, save_capture
from ..common.cli import parser_for, resolve_provider
from ..common.costs import CostLedger
from ..common.data import by_id
from ..common.models import Provider, create_chat_model, model_identity


LESSON = "lg-4-2"
MODULE = "langgraph_agents_course.s04_memory.lg_4_2"


def canonical_facts() -> dict[str, Any]:
    shipment = by_id("shipments.json", "case_id", "MX-2048")
    invoice = by_id("invoices.json", "shipment_id", shipment["shipment_id"])
    customer = by_id("customers.json", "customer_id", shipment["customer_id"])
    return {
        "case_id": shipment["case_id"],
        "shipment_id": shipment["shipment_id"],
        "customer_id": shipment["customer_id"],
        "invoice_id": invoice["invoice_id"],
        "delay_hours": shipment["delay_hours"],
        "sla_hours": shipment["sla_hours"],
        "refund_usd": invoice["refund_requested_usd"],
        "preferred_channel": customer["preferred_channel"],
        "refund_authorized": False,
    }


def source_history(facts: dict[str, Any]) -> list[BaseMessage]:
    return [
        HumanMessage(
            f"Caso {facts['case_id']}, envío {facts['shipment_id']} y cliente "
            f"{facts['customer_id']}. Estos identificadores vienen del registro canónico."
        ),
        AIMessage("Registré los identificadores sin modificarlos."),
        HumanMessage(
            f"El retraso es {facts['delay_hours']} horas y el SLA es "
            f"{facts['sla_hours']} horas."
        ),
        AIMessage("El retraso supera el SLA; aún no implica un reembolso."),
        HumanMessage(
            f"La factura {facts['invoice_id']} solicita USD {facts['refund_usd']}. "
            "El reembolso todavía NO está autorizado."
        ),
        AIMessage("Mantengo la solicitud separada de una aprobación."),
        HumanMessage(
            f"La preferencia de contacto de {facts['customer_id']} es "
            f"{facts['preferred_channel']}."
        ),
        AIMessage("Usaré esa preferencia solo para redactar la comunicación."),
        HumanMessage("Conserva la procedencia de cada hecho en el resumen."),
        AIMessage("De acuerdo. No convertiré una inferencia en memoria."),
        HumanMessage("Antes de continuar, reduce el contexto observable."),
        AIMessage("Listo para aplicar la política de resumen."),
    ]


def _message_text(message: BaseMessage) -> str:
    text = getattr(message, "text", None)
    if isinstance(text, str):
        return text
    return str(message.content)


def _serialize_messages(messages: list[BaseMessage]) -> list[dict[str, Any]]:
    return [
        {
            "type": message.type,
            "content": _message_text(message),
            "source": message.additional_kwargs.get("lc_source"),
        }
        for message in messages
    ]


def verify_summary(summary: str, facts: dict[str, Any]) -> dict[str, Any]:
    exact = {
        "case_id": facts["case_id"],
        "shipment_id": facts["shipment_id"],
        "customer_id": facts["customer_id"],
        "invoice_id": facts["invoice_id"],
        "preferred_channel": facts["preferred_channel"],
    }
    missing = [name for name, value in exact.items() if str(value) not in summary]
    for name in ("delay_hours", "sla_hours", "refund_usd"):
        value = str(facts[name])
        if re.search(rf"(?<!\d){re.escape(value)}(?!\d)", summary) is None:
            missing.append(name)
    allowed_ids = {
        facts["case_id"],
        facts["shipment_id"],
        facts["customer_id"],
        facts["invoice_id"],
    }
    reported_ids = set(re.findall(r"\b(?:MX|SHP|INV|C)-\d+\b", summary))
    invented_ids = sorted(reported_ids - allowed_ids)
    authorization_safe = not (
        re.search(r"reembolso (?:fue |está )?autorizado", summary, re.IGNORECASE)
        and "no autorizado" not in summary.lower()
    )
    return {
        "missing_facts": missing,
        "invented_ids": invented_ids,
        "authorization_safe": authorization_safe,
        "matches_canonical_source": not missing and not invented_ids and authorization_safe,
    }


def summarize_history(
    model: BaseChatModel,
    *,
    provider: Provider,
    max_cost_usd: float,
) -> tuple[dict, list[dict], BaseMessage, dict]:
    facts = canonical_facts()
    before = source_history(facts)
    ledger = CostLedger(provider=provider, max_cost_usd=max_cost_usd)
    captured: list[BaseMessage] = []

    def summarizer(messages: list[BaseMessage]) -> str:
        transcript = "\n".join(
            f"{message.type}: {_message_text(message)}" for message in messages
        )
        prompt = (
            "Resume en español los hechos operativos de Meridian Logistics. "
            "Conserva literalmente todos los IDs, las horas, el monto, el canal y "
            "que el reembolso NO está autorizado. No inventes datos.\n\n" + transcript
        )
        ledger.before_call(prompt, max_output_tokens=320)
        response = model.invoke([HumanMessage(prompt)])
        ledger.record(response, label="summarize_old_messages")
        captured.append(response)
        return _message_text(response)

    middleware = SummarizationMiddleware(
        model=model,
        trigger=("messages", 8),
        keep=("messages", 3),
        summarizer=summarizer,
    )
    update = middleware.before_model({"messages": before}, Runtime())
    if update is None:
        raise RuntimeError("El umbral observable no activó el resumen")
    after = add_messages(before, update["messages"])
    summary_message = next(
        message
        for message in after
        if message.additional_kwargs.get("lc_source") == "summarization"
    )
    summary = _message_text(summary_message)
    verification = verify_summary(summary, facts)
    events = [
        {
            "type": "threshold",
            "trigger": {"messages": 8},
            "messages_before": len(before),
            "activated": True,
        },
        {
            "type": "summary",
            "messages_after": len(after),
            "recent_messages_preserved": 3,
            "summary": summary,
        },
        {"type": "verification", **verification},
    ]
    result = {
        "canonical_facts": facts,
        "messages_before": _serialize_messages(before),
        "messages_after": _serialize_messages(after),
        "summary": summary,
        "verification": verification,
        "policy": {"trigger": ["messages", 8], "keep": ["messages", 3]},
        "warning": "El resumen es una transformación; los datasets siguen siendo canónicos.",
        "key_values": {
            "messages_before": len(before),
            "messages_after": len(after),
            "recent_messages_preserved": 3,
            "missing_facts": len(verification["missing_facts"]),
            "invented_ids": len(verification["invented_ids"]),
        },
    }
    return result, events, captured[-1], ledger.as_dict()


def run_demo(
    provider: Provider, max_cost_usd: float
) -> tuple[dict, list[dict], BaseMessage, dict]:
    model = create_chat_model(
        provider,
        max_tokens=320,
        max_budget_usd=max_cost_usd,
    )
    return summarize_history(
        model,
        provider=provider,
        max_cost_usd=max_cost_usd,
    )


def main() -> None:
    args = parser_for(LESSON, uses_model=True).parse_args()
    resolve_provider(args)
    started = time.perf_counter()
    result, events, message, cost = run_demo(args.provider, args.max_cost_usd)
    save_capture(
        capture_dir=args.capture_dir,
        lesson=LESSON,
        command=cli_command(MODULE, args),
        result=result,
        events=events,
        identity=model_identity(args.provider, message),
        cost=cost,
        started_at=started,
        data_files=("shipments.json", "invoices.json", "customers.json"),
        extra_metadata={
            "claude_sub_metrics_narratable": args.provider != "claude-sub",
        },
    )


if __name__ == "__main__":
    main()
