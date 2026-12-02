"""lg-6-2: supervisor que llama especialistas como tools de contexto corto."""

from __future__ import annotations

import json
import time
from typing import Any

from langchain.agents import create_agent
from langchain.tools import tool
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage

from ..common.capture import cli_command, save_capture
from ..common.cli import parser_for, resolve_provider
from ..common.costs import CostLedger
from ..common.data import by_id
from ..common.models import create_chat_model, model_identity
from ._model_io import jsonable, message_text


LESSON = "lg-6-2"
MODULE = "langgraph_agents_course.s06_multi_agent.lg_6_2"
SPECIALISTS = ("tracking", "billing", "communication")


def specialist_contexts(case_id: str = "MX-2048") -> dict[str, dict[str, Any]]:
    """Contrato visible: ningún especialista recibe el expediente completo."""
    shipment = by_id("shipments.json", "case_id", case_id)
    invoice = by_id("invoices.json", "shipment_id", shipment["shipment_id"])
    customer = by_id("customers.json", "customer_id", shipment["customer_id"])
    return {
        "tracking": {
            "shipment_id": shipment["shipment_id"],
            "status": shipment["status"],
            "delay_hours": shipment["delay_hours"],
            "sla_hours": shipment["sla_hours"],
            "last_scan": shipment["last_scan"],
        },
        "billing": {
            "invoice_id": invoice["invoice_id"],
            "status": invoice["status"],
            "refund_requested_usd": invoice["refund_requested_usd"],
            "approval_status": "pending",
        },
        "communication": {
            "customer_id": customer["customer_id"],
            "preferred_channel": customer["preferred_channel"],
            "language": customer["language"],
            "case_status": shipment["status"],
        },
    }


def specialist_context(role: str, case_id: str = "MX-2048") -> dict[str, Any]:
    """Devuelve el contrato público de un especialista concreto."""
    if role not in SPECIALISTS:
        raise ValueError(f"Especialista desconocido: {role}")
    return specialist_contexts(case_id)[role]


def _final_ai_message(result: dict[str, Any]) -> AIMessage:
    for message in reversed(result["messages"]):
        if isinstance(message, AIMessage):
            return message
    raise RuntimeError("El agente no devolvió AIMessage")


def run_demo(
    models: dict[str, BaseChatModel],
    ledger: CostLedger,
    *,
    subscription_dispatch: bool = False,
) -> tuple[dict[str, Any], list[dict[str, Any]], AIMessage]:
    contexts = specialist_contexts()
    delegations: list[dict[str, Any]] = []
    specialists = {
        name: create_agent(
            models[name],
            tools=[],
            system_prompt=(
                f"Eres el especialista de {name} de Meridian Logistics. "
                "Responde en máximo dos oraciones usando solo el contexto recibido."
            ),
            name=f"{name}_agent",
        )
        for name in SPECIALISTS
    }

    def invoke_specialist(name: str, case_id: str) -> str:
        context = contexts[name]
        delegations.append({
            "specialist": name,
            "case_id": case_id,
            "context_keys": sorted(context),
            "context": context,
        })
        prompt = json.dumps(context, ensure_ascii=False)
        ledger.before_call(prompt, max_output_tokens=220)
        result = specialists[name].invoke({
            "messages": [{"role": "user", "content": prompt}]
        })
        message = _final_ai_message(result)
        ledger.record(message, label=f"specialist:{name}")
        return message_text(message)

    @tool("tracking_specialist")
    def tracking_specialist(case_id: str) -> str:
        """Consulta estado, escaneos y SLA del envío del caso."""
        return invoke_specialist("tracking", case_id)

    @tool("billing_specialist")
    def billing_specialist(case_id: str) -> str:
        """Consulta factura y solicitud de reembolso sin ejecutarla."""
        return invoke_specialist("billing", case_id)

    @tool("communication_specialist")
    def communication_specialist(case_id: str) -> str:
        """Propone canal y tono; nunca promete un reembolso."""
        return invoke_specialist("communication", case_id)

    supervisor_tools = [
        tracking_specialist, billing_specialist, communication_specialist
    ]
    user_request = (
        "Analiza MX-2048, coordina los tres especialistas y recomienda el siguiente paso."
    )
    if subscription_dispatch:
        # Claude Code agrega un system prompt grande. Un loop completo de tools
        # excedió honestamente el corte de USD 0.25 de esta demo. Despachamos las
        # mismas tools de forma explícita y dejamos el path oficial intacto.
        specialist_results = {
            specialist.name: specialist.invoke({"case_id": "MX-2048"})
            for specialist in supervisor_tools
        }
        supervisor = create_agent(
            models["supervisor"],
            tools=[],
            system_prompt=(
                "Eres supervisor de Meridian Logistics. Sintetiza los resultados "
                "de las tres tools ya ejecutadas; no prometas reembolsos."
            ),
            name="meridian_supervisor_subscription",
        )
        synthesis = user_request + "\nResultados: " + json.dumps(
            specialist_results, ensure_ascii=False
        )
        ledger.before_call(synthesis, max_output_tokens=320)
        response = supervisor.invoke({
            "messages": [{"role": "user", "content": synthesis}]
        })
    else:
        supervisor = create_agent(
            models["supervisor"],
            tools=supervisor_tools,
            system_prompt=(
                "Eres supervisor de Meridian Logistics. Para MX-2048 llama exactamente "
                "una vez a tracking_specialist, billing_specialist y "
                "communication_specialist. Después entrega una recomendación breve. "
                "No ejecutes reembolsos y no inventes hechos."
            ),
            name="meridian_supervisor",
        )
        ledger.before_call(user_request, max_output_tokens=700)
        response = supervisor.invoke({
            "messages": [{"role": "user", "content": user_request}]
        }, config={"recursion_limit": 12})

    supervisor_messages = [
        message for message in response["messages"] if isinstance(message, AIMessage)
    ]
    for index, message in enumerate(supervisor_messages, 1):
        ledger.record(message, label=f"supervisor:{index}")
    final_message = supervisor_messages[-1]
    tool_calls = [
        call
        for message in supervisor_messages
        for call in getattr(message, "tool_calls", [])
    ]
    events = [
        {"sequence": index + 1, "type": "delegation", **item}
        for index, item in enumerate(delegations)
    ]
    events.append({
        "sequence": len(events) + 1,
        "type": "supervisor_result",
        "tool_calls": tool_calls,
        "content": message_text(final_message),
    })
    seen = sorted({item["specialist"] for item in delegations})
    result = {
        "case_id": "MX-2048",
        "delegations": delegations,
        "supervisor_tool_calls": jsonable(tool_calls),
        "recommendation": message_text(final_message),
        "context_contract": "Cada tool reconstruye solo el contexto permitido.",
        "execution_mode": (
            "explicit_tool_dispatch_for_claude_code"
            if subscription_dispatch
            else "create_agent_tool_loop"
        ),
        "key_values": {
            "delegation_count": len(delegations),
            "specialists_seen": seen,
            "all_specialists_called": seen == sorted(SPECIALISTS),
            "model_calls": len(ledger.calls),
        },
    }
    return result, events, final_message


def main() -> None:
    args = parser_for(LESSON, uses_model=True).parse_args()
    resolve_provider(args)
    started = time.perf_counter()
    ledger = CostLedger(args.provider, args.max_cost_usd)
    models = {
        name: create_chat_model(
            args.provider, max_tokens=320, max_budget_usd=args.max_cost_usd
        )
        for name in (*SPECIALISTS, "supervisor")
    }
    result, events, last_message = run_demo(
        models,
        ledger,
        # La fábrica compartida ya verifica bind_tools + ToolNode para
        # claude-sub mediante su wrapper CLI mínimo. La captura usa ese loop
        # real; el dispatch explícito queda solo para pruebas de contingencia.
        subscription_dispatch=False,
    )
    save_capture(
        capture_dir=args.capture_dir,
        lesson=LESSON,
        command=cli_command(MODULE, args),
        result=result,
        events=events,
        identity=model_identity(args.provider, last_message),
        cost=ledger.as_dict(),
        started_at=started,
        data_files=("shipments.json", "invoices.json", "customers.json"),
        extra_metadata={
            "ollama_variant": "experimental" if args.provider == "ollama" else None,
            "claude_sub_metrics_narratable": args.provider != "claude-sub",
            "claude_sub_tool_adapter": (
                "bind_tools usa el wrapper CLI mínimo; LangGraph ejecuta cada "
                "tool y conserva el loop real del supervisor."
                if args.provider == "claude-sub"
                else None
            ),
        },
    )


if __name__ == "__main__":
    main()
