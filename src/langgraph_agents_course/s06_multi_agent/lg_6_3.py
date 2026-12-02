"""lg-6-3: handoff persistente con Command.PARENT y ToolMessage correlacionado."""

from __future__ import annotations

import time
from typing import Any

from langchain.tools import ToolRuntime, tool
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, MessagesState, StateGraph
from langgraph.prebuilt import ToolNode, tools_condition
from langgraph.types import Command

from ..common.capture import cli_command, save_capture
from ..common.cli import parser_for, resolve_provider
from ..common.costs import CostLedger
from ..common.models import create_chat_model, model_identity
from ._model_io import jsonable, message_text


LESSON = "lg-6-3"
MODULE = "langgraph_agents_course.s06_multi_agent.lg_6_3"


class HandoffState(MessagesState):
    active_agent: str


def handoff_command(
    tool_call_id: str,
    source_message: AIMessage | None = None,
) -> Command:
    """Construye la transferencia y completa el tool call que la originó."""
    messages: list[Any] = []
    if source_message is not None:
        messages.append(source_message)
    messages.append(ToolMessage(
        content="Transferencia aceptada por billing.",
        tool_call_id=tool_call_id,
        name="transfer_to_billing",
    ))
    return Command(
        graph=Command.PARENT,
        goto="billing",
        update={
            "active_agent": "billing",
            "messages": messages,
        },
    )


@tool
def transfer_to_billing(runtime: ToolRuntime) -> Command:
    """Transfiere la conversación al especialista de facturación."""
    source_message = runtime.state["messages"][-1]
    if not isinstance(source_message, AIMessage):
        raise TypeError("El handoff requiere el AIMessage que originó el tool call")
    return handoff_command(str(runtime.tool_call_id), source_message)


def build_graph(
    model: BaseChatModel,
    ledger: CostLedger,
    message_sink: list[AIMessage],
    *,
    checkpointer: InMemorySaver,
    subscription_dispatch: bool = False,
    subscription_billing_context: bool = False,
):
    triage_model = None if subscription_dispatch else model.bind_tools([transfer_to_billing])

    def call_triage(state: HandoffState) -> dict[str, Any]:
        prompt = (
            "Eres triage. Si el usuario pregunta por factura o reembolso, debes "
            "llamar transfer_to_billing. No contestes el caso tú mismo."
        )
        if subscription_dispatch:
            # El tool call es determinista en la ruta de suscripción porque el
            # system prompt del CLI rompe el corte de USD 0.25 al ligar tools.
            message = AIMessage(
                content="Transfiero la conversación a billing.",
                tool_calls=[{
                    "name": "transfer_to_billing",
                    "args": {},
                    "id": "handoff-billing-MX-2048",
                }],
            )
        else:
            ledger.before_call(
                prompt + message_text(state["messages"][-1]), max_output_tokens=220
            )
            message = triage_model.invoke([SystemMessage(prompt), *state["messages"]])
            ledger.record(message, label="triage")
        message_sink.append(message)
        return {"messages": [message]}

    triage_builder = StateGraph(HandoffState)
    triage_builder.add_node("call_triage", call_triage)
    triage_builder.add_node("tools", ToolNode([transfer_to_billing]))
    triage_builder.add_edge(START, "call_triage")
    triage_builder.add_conditional_edges(
        "call_triage", tools_condition, {"tools": "tools", "__end__": END}
    )
    triage_builder.add_edge("tools", END)
    triage_graph = triage_builder.compile()

    def call_billing(state: HandoffState) -> dict[str, Any]:
        prompt = (
            "Eres billing. Mantén la solicitud pendiente de aprobación humana. "
            "Responde brevemente y nunca confirmes que el reembolso ya ocurrió."
        )
        latest_user = next(
            message
            for message in reversed(state["messages"])
            if isinstance(message, HumanMessage)
        )
        ledger.before_call(prompt + message_text(latest_user), max_output_tokens=260)
        model_messages = (
            [SystemMessage(prompt), latest_user]
            if subscription_dispatch or subscription_billing_context
            else [SystemMessage(prompt), *state["messages"]]
        )
        # ``main`` ya inyecta el proveedor real. Mantener esa dependencia
        # permite probar el flujo completo con un fake sin abrir otra sesión.
        billing_model = (
            model.bind_tools([]) if subscription_billing_context else model
        )
        message = billing_model.invoke(model_messages)
        ledger.record(message, label="billing")
        message_sink.append(message)
        return {"messages": [message], "active_agent": "billing"}

    def route_active(state: HandoffState) -> str:
        return state.get("active_agent", "triage")

    parent = StateGraph(HandoffState)
    parent.add_node("triage", triage_graph)
    parent.add_node("billing", call_billing)
    parent.add_conditional_edges(
        START, route_active, {"triage": "triage", "billing": "billing"}
    )
    parent.add_edge("triage", END)
    parent.add_edge("billing", END)
    return parent.compile(checkpointer=checkpointer)


def run_demo(
    model: BaseChatModel,
    ledger: CostLedger,
    *,
    subscription_dispatch: bool = False,
    subscription_billing_context: bool = False,
) -> tuple[dict[str, Any], list[dict[str, Any]], AIMessage]:
    messages: list[AIMessage] = []
    graph = build_graph(
        model,
        ledger,
        messages,
        checkpointer=InMemorySaver(),
        subscription_dispatch=subscription_dispatch,
        subscription_billing_context=subscription_billing_context,
    )
    config = {"configurable": {"thread_id": "handoff-MX-2048"}}
    events: list[dict[str, Any]] = []

    turns = (
        "Necesito revisar la factura y el reembolso de MX-2048.",
        "¿El reembolso ya fue aprobado?",
    )
    snapshots: list[dict[str, Any]] = []
    for turn_number, user_text in enumerate(turns, 1):
        payload: HandoffState = {
            "messages": [HumanMessage(user_text)],
            **({"active_agent": "triage"} if turn_number == 1 else {}),
        }
        for part in graph.stream(
            payload, config=config, stream_mode="updates", version="v2"
        ):
            events.append({
                "sequence": len(events) + 1,
                "turn": turn_number,
                "type": part["type"],
                "namespace": list(part["ns"]),
                "data": jsonable(part["data"]),
            })
        state = graph.get_state(config).values
        snapshots.append({
            "turn": turn_number,
            "active_agent": state["active_agent"],
            "message_count": len(state["messages"]),
        })

    final = graph.get_state(config).values
    tool_messages = [
        message for message in final["messages"] if isinstance(message, ToolMessage)
    ]
    triage_calls = [
        call for message in final["messages"] if isinstance(message, AIMessage)
        for call in getattr(message, "tool_calls", [])
        if call["name"] == "transfer_to_billing"
    ]
    correlated = bool(tool_messages and triage_calls) and (
        tool_messages[0].tool_call_id == triage_calls[0]["id"]
    )
    result = {
        "thread_id": config["configurable"]["thread_id"],
        "turns": snapshots,
        "transcript": jsonable(final["messages"]),
        "execution_mode": (
            "deterministic_handoff_tool_call_for_claude_code"
            if subscription_dispatch
            else "model_tool_call"
        ),
        "key_values": {
            "active_agent_after_turn_1": snapshots[0]["active_agent"],
            "active_agent_after_turn_2": snapshots[1]["active_agent"],
            "tool_message_correlated": correlated,
            "handoff_tool_call_id": tool_messages[0].tool_call_id if tool_messages else None,
            "model_calls": len(ledger.calls),
        },
    }
    return result, events, messages[-1]


def main() -> None:
    args = parser_for(LESSON, uses_model=True).parse_args()
    resolve_provider(args)
    started = time.perf_counter()
    ledger = CostLedger(args.provider, args.max_cost_usd)
    model = create_chat_model(args.provider, max_tokens=320, max_budget_usd=args.max_cost_usd)
    result, events, last_message = run_demo(
        model,
        ledger,
        # claude-sub enlaza la tool con el wrapper CLI mínimo verificado. La
        # propuesta del handoff también nace del modelo en la captura real.
        subscription_dispatch=False,
        # El session_id del wrapper CLI no pertenece al Agent SDK. Billing
        # recibe su contrato corto y el último turno, sin intentar reanudarlo.
        subscription_billing_context=args.provider == "claude-sub",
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
        data_files=("shipments.json", "invoices.json"),
        extra_metadata={
            "claude_sub_metrics_narratable": args.provider != "claude-sub",
            "claude_sub_tool_adapter": (
                "bind_tools usa el wrapper CLI mínimo; ToolNode ejecuta el "
                "Command.PARENT; billing reutiliza el mismo wrapper sin tools "
                "internos ni session_id efímero."
                if args.provider == "claude-sub"
                else None
            ),
        },
    )


if __name__ == "__main__":
    main()
