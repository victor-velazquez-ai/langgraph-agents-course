from __future__ import annotations

import argparse
import json
from pathlib import Path

from langchain.messages import HumanMessage, ToolMessage
from langchain.tools import tool
from langgraph.graph import END, START, MessagesState, StateGraph
from langgraph.prebuilt import ToolNode, tools_condition
from pydantic import BaseModel

from langgraph_agents_course.common.models import create_chat_model, model_identity


class Triage(BaseModel):
    case_id: str
    priority: str


@tool
def lookup_case(case_id: str) -> str:
    """Consulta un expediente ficticio por su identificador."""
    return json.dumps({"case_id": case_id, "status": "delayed"})


def evaluate() -> dict[str, object]:
    results: dict[str, object] = {"provider": "claude-sub", "calls": 3}

    streaming_model = create_chat_model("claude-sub", max_budget_usd=0.02)
    chunks = list(streaming_model.stream("Responde solo: hola"))
    results["streaming"] = {
        "ok": bool(chunks),
        "chunk_count": len(chunks),
        "content": "".join(str(chunk.content) for chunk in chunks).strip(),
    }

    structured_model = create_chat_model("claude-sub", max_budget_usd=0.02)
    structured = structured_model.with_structured_output(Triage).invoke(
        "Devuelve case_id MX-2048 y priority high."
    )
    results["structured_output"] = {
        "ok": isinstance(structured, Triage),
        "value": structured.model_dump(),
        "implementation": "JSON prompting del adaptador; no tool_choice forzado",
    }

    bound = create_chat_model("claude-sub", max_budget_usd=0.02).bind_tools(
        [lookup_case]
    )

    def agent(state: MessagesState):
        return {"messages": [bound.invoke(state["messages"])]}

    builder = StateGraph(MessagesState)
    builder.add_node("agent", agent)
    builder.add_node("tools", ToolNode([lookup_case]))
    builder.add_edge(START, "agent")
    builder.add_conditional_edges(
        "agent", tools_condition, {"tools": "tools", END: END}
    )
    builder.add_edge("tools", END)
    final = builder.compile().invoke(
        {"messages": [HumanMessage("Usa lookup_case para MX-2048.")]}
    )
    ai_message = final["messages"][1]
    tool_messages = [
        message for message in final["messages"] if isinstance(message, ToolMessage)
    ]
    identity = model_identity("claude-sub", ai_message)
    results["bind_tools_langgraph"] = {
        "ok": bool(ai_message.tool_calls and tool_messages),
        "tool_calls": ai_message.tool_calls,
        "tool_results": [message.content for message in tool_messages],
    }
    results["identity"] = {
        "model": identity.model,
        "adapter": identity.adapter,
        "adapter_version": identity.adapter_version,
    }
    return results


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    payload = json.dumps(evaluate(), ensure_ascii=False, indent=2) + "\n"
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(payload, encoding="utf-8")
    print(payload, end="")


if __name__ == "__main__":
    main()
