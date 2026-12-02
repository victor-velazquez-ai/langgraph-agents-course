"""lg-4-1: distinguir estado de thread y memoria compartida en Store."""

from __future__ import annotations

import time
from typing import TypedDict

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.runtime import Runtime
from langgraph.store.memory import InMemoryStore

from ..common.capture import cli_command, deterministic_identity, save_capture
from ..common.cli import parser_for


LESSON = "lg-4-1"
MODULE = "langgraph_agents_course.s04_memory.lg_4_1"


class CustomerContext(TypedDict):
    customer_id: str


class MemoryState(TypedDict, total=False):
    case_id: str
    preference_update: str
    channel: str | None
    memory_found: bool
    provenance: dict | None
    namespace: list[str]
    input_keys: list[str]


def sync_preference(
    state: MemoryState, runtime: Runtime[CustomerContext]
) -> dict:
    if runtime.store is None:
        raise RuntimeError("La demo necesita un Store compilado")
    customer_id = runtime.context["customer_id"]
    namespace = ("customers", customer_id, "preferences")
    input_keys = sorted(state)
    if update := state.get("preference_update"):
        runtime.store.put(
            namespace,
            "preferred_channel",
            {
                "channel": update,
                "source": f"case:{state['case_id']}",
                "recorded_by": "human_operator",
            },
        )
    items = runtime.store.search(namespace)
    memory = items[0].value if items else None
    return {
        "channel": memory["channel"] if memory else None,
        "memory_found": memory is not None,
        "provenance": memory,
        "namespace": list(namespace),
        "input_keys": input_keys,
    }


def build_graph(store: InMemoryStore):
    builder = StateGraph(MemoryState, context_schema=CustomerContext)
    builder.add_node("sync_preference", sync_preference)
    builder.add_edge(START, "sync_preference")
    builder.add_edge("sync_preference", END)
    return builder.compile(checkpointer=InMemorySaver(), store=store)


def run_demo() -> tuple[dict, list[dict]]:
    store = InMemoryStore()
    graph = build_graph(store)
    first = graph.invoke(
        {"case_id": "MX-2048", "preference_update": "whatsapp"},
        {"configurable": {"thread_id": "C-104-thread-1"}},
        context={"customer_id": "C-104"},
    )
    second = graph.invoke(
        {"case_id": "MX-2057"},
        {"configurable": {"thread_id": "C-104-thread-2"}},
        context={"customer_id": "C-104"},
    )
    isolated = graph.invoke(
        {"case_id": "MX-2051"},
        {"configurable": {"thread_id": "C-207-thread-1"}},
        context={"customer_id": "C-207"},
    )
    events = [
        {
            "type": "store_write",
            "thread_id": "C-104-thread-1",
            "namespace": first["namespace"],
            "channel": first["channel"],
        },
        {
            "type": "store_read",
            "thread_id": "C-104-thread-2",
            "namespace": second["namespace"],
            "channel": second["channel"],
            "input_had_preference": "preference_update" in second["input_keys"],
        },
        {
            "type": "isolation_check",
            "thread_id": "C-207-thread-1",
            "namespace": isolated["namespace"],
            "memory_found": isolated["memory_found"],
        },
    ]
    result = {
        "customer_c104_thread_1": first,
        "customer_c104_thread_2": second,
        "customer_c207_thread_1": isolated,
        "explanation": {
            "checkpointer": "conserva el estado dentro de cada thread_id",
            "store": "comparte hechos entre threads del mismo namespace",
        },
        "key_values": {
            "remembered_channel": second["channel"],
            "shared_across_threads": second["memory_found"],
            "other_customer_memory_found": isolated["memory_found"],
            "provenance": second["provenance"]["source"],
        },
    }
    return result, events


def main() -> None:
    args = parser_for(LESSON, uses_model=False).parse_args()
    started = time.perf_counter()
    result, events = run_demo()
    save_capture(
        capture_dir=args.capture_dir,
        lesson=LESSON,
        command=cli_command(MODULE, args),
        result=result,
        events=events,
        identity=deterministic_identity(),
        cost={"call_count": 0, "total_cost_usd": 0.0},
        started_at=started,
        data_files=("customers.json", "shipments.json"),
    )


if __name__ == "__main__":
    main()
