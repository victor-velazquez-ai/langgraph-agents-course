"""lg-2-4: un thread recuperado por otro proceso mediante SQLite."""

from __future__ import annotations

import multiprocessing
import os
import sqlite3
import time
from collections.abc import Callable
from pathlib import Path
from queue import Empty
from typing import Any, TypedDict

from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, START, StateGraph

from ..common.capture import deterministic_identity, save_capture
from ..common.cli import parser_for
from ._output import frozen_command, terminal_outputs


LESSON = "lg-2-4"
MODULE = "langgraph_agents_course.s02_core.lg_2_4"
THREAD_ID = "thread-MX-2048"


class ThreadState(TypedDict):
    case_id: str
    notes: list[str]
    visits: int


def remember(state: ThreadState) -> dict:
    visit = state.get("visits", 0) + 1
    return {"visits": visit, "notes": [*state.get("notes", []), f"visit-{visit}"]}


def build_graph(saver: SqliteSaver):
    builder = StateGraph(ThreadState)
    builder.add_node("remember", remember)
    builder.add_edge(START, "remember")
    builder.add_edge("remember", END)
    return builder.compile(checkpointer=saver)


def open_graph(db_path: Path):
    connection = sqlite3.connect(db_path, check_same_thread=False)
    return connection, build_graph(SqliteSaver(connection))


def _first_process(db_path: str, output: Any) -> None:
    config = {"configurable": {"thread_id": THREAD_ID}}
    connection, graph = open_graph(Path(db_path))
    try:
        state = graph.invoke(
            {"case_id": "MX-2048", "notes": [], "visits": 0}, config
        )
        checkpoints = len(list(graph.get_state_history(config)))
    finally:
        connection.close()
    output.put(
        {
            "phase": "first_process",
            "process_id": os.getpid(),
            "state": state,
            "checkpoints": checkpoints,
            "database_closed": True,
        }
    )


def _second_process(db_path: str, output: Any) -> None:
    config = {"configurable": {"thread_id": THREAD_ID}}
    connection, graph = open_graph(Path(db_path))
    try:
        recovered = dict(graph.get_state(config).values)
        state = graph.invoke({}, config)
        checkpoints = len(list(graph.get_state_history(config)))
    finally:
        connection.close()
    output.put(
        {
            "phase": "second_process",
            "process_id": os.getpid(),
            "recovered_before_invoke": recovered,
            "state": state,
            "checkpoints": checkpoints,
            "database_closed": True,
        }
    )


def _run_child(target: Callable[[str, Any], None], db_path: Path) -> dict:
    context = multiprocessing.get_context("spawn")
    output = context.Queue()
    process = context.Process(target=target, args=(str(db_path), output))
    process.start()
    process.join(timeout=30)
    if process.is_alive():
        process.terminate()
        process.join(timeout=5)
        raise TimeoutError(f"{target.__name__} no terminó en 30 segundos")
    if process.exitcode != 0:
        raise RuntimeError(f"{target.__name__} terminó con código {process.exitcode}")
    try:
        return output.get(timeout=5)
    except Empty as exc:
        raise RuntimeError(f"{target.__name__} no devolvió evidencia") from exc
    finally:
        output.close()


def run_demo(db_path: Path) -> tuple[dict, list[dict]]:
    first = _run_child(_first_process, db_path)
    second = _run_child(_second_process, db_path)
    recovered = second["recovered_before_invoke"]
    events = [
        {
            "sequence": 1,
            "type": "process_exit",
            "phase": first["phase"],
            "process_id": first["process_id"],
            "visits": first["state"]["visits"],
            "database_closed": first["database_closed"],
        },
        {
            "sequence": 2,
            "type": "checkpoint_recovered",
            "phase": second["phase"],
            "process_id": second["process_id"],
            "visits": recovered["visits"],
        },
        {
            "sequence": 3,
            "type": "process_exit",
            "phase": second["phase"],
            "process_id": second["process_id"],
            "visits": second["state"]["visits"],
            "database_closed": second["database_closed"],
        },
    ]
    result = {
        "thread_id": THREAD_ID,
        "first_process": first,
        "second_process": second,
        "sqlite_file": db_path.name,
        "process_boundary_verified": first["process_id"] != second["process_id"],
        "key_values": {
            "visits_before_restart": first["state"]["visits"],
            "visits_recovered": recovered["visits"],
            "visits_after_restart": second["state"]["visits"],
            "sqlite_bytes": db_path.stat().st_size,
        },
    }
    return result, events


def main() -> None:
    args = parser_for(LESSON, uses_model=False).parse_args()
    args.capture_dir.mkdir(parents=True, exist_ok=True)
    db_path = args.capture_dir / "checkpoints.sqlite"
    # Solo se limpian los tres archivos exactos de esta captura reproducible.
    for candidate in (
        db_path,
        db_path.with_name(db_path.name + "-wal"),
        db_path.with_name(db_path.name + "-shm"),
    ):
        if candidate.exists():
            candidate.unlink()

    started = time.perf_counter()
    result, events = run_demo(db_path)
    stdout, ansi = terminal_outputs(LESSON, result)
    save_capture(
        capture_dir=args.capture_dir,
        lesson=LESSON,
        command=frozen_command(MODULE, args),
        result=result,
        events=events,
        identity=deterministic_identity(),
        cost={"call_count": 0, "total_cost_usd": 0.0},
        started_at=started,
        stdout_text=stdout,
        ansi_text=ansi,
    )


if __name__ == "__main__":
    main()
