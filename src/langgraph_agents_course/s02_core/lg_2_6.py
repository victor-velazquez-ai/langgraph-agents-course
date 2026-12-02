"""lg-2-6: RetryPolicy para fallos transitorios y límite para ciclos."""

from __future__ import annotations

import time
from typing import TypedDict

from langgraph.errors import GraphRecursionError
from langgraph.graph import END, START, StateGraph
from langgraph.types import RetryPolicy

from ..common.capture import deterministic_identity, save_capture
from ..common.cli import parser_for
from ._output import frozen_command, terminal_outputs


LESSON = "lg-2-6"
MODULE = "langgraph_agents_course.s02_core.lg_2_6"


class LookupState(TypedDict, total=False):
    shipment_id: str
    status: str
    attempts: int


class FlakyTrackingLookup:
    """Fallo inyectado y observable: las dos primeras llamadas son transitorias."""

    def __init__(self, failures_before_success: int = 2) -> None:
        self.failures_before_success = failures_before_success
        self.attempts = 0
        self.events: list[dict] = []

    def __call__(self, state: LookupState) -> dict:
        self.attempts += 1
        if self.attempts <= self.failures_before_success:
            self.events.append(
                {
                    "type": "lookup_attempt",
                    "attempt": self.attempts,
                    "outcome": "ConnectionError",
                }
            )
            raise ConnectionError("tracking temporalmente no disponible")
        self.events.append(
            {
                "type": "lookup_attempt",
                "attempt": self.attempts,
                "outcome": "success",
            }
        )
        return {"status": "delayed", "attempts": self.attempts}


def build_retry_graph(lookup: FlakyTrackingLookup, max_attempts: int = 3):
    builder = StateGraph(LookupState)
    builder.add_node(
        "lookup",
        lookup,
        retry_policy=RetryPolicy(
            initial_interval=0.0,
            backoff_factor=1.0,
            max_interval=0.0,
            max_attempts=max_attempts,
            jitter=False,
            retry_on=ConnectionError,
        ),
    )
    builder.add_edge(START, "lookup")
    builder.add_edge("lookup", END)
    return builder.compile()


class LoopState(TypedDict):
    steps: int


def build_infinite_graph(observed_steps: list[int]):
    def spin(state: LoopState) -> dict:
        step = state["steps"] + 1
        observed_steps.append(step)
        return {"steps": step}

    builder = StateGraph(LoopState)
    builder.add_node("spin", spin)
    builder.add_edge(START, "spin")
    builder.add_edge("spin", "spin")
    return builder.compile()


def run_demo() -> tuple[dict, list[dict]]:
    lookup = FlakyTrackingLookup(failures_before_success=2)
    recovered = build_retry_graph(lookup, max_attempts=3).invoke(
        {"shipment_id": "SHP-2048"}
    )

    observed_steps: list[int] = []
    recursion_limit = 4
    recursion_error: GraphRecursionError | None = None
    try:
        build_infinite_graph(observed_steps).invoke(
            {"steps": 0}, {"recursion_limit": recursion_limit}
        )
    except GraphRecursionError as exc:
        recursion_error = exc

    if recursion_error is None:
        raise AssertionError("El ciclo infinito no produjo GraphRecursionError")

    events = [
        {"sequence": index, **event}
        for index, event in enumerate(lookup.events, start=1)
    ]
    events.append(
        {
            "sequence": len(events) + 1,
            "type": "recursion_guard",
            "error": type(recursion_error).__name__,
            "recursion_limit": recursion_limit,
            "observed_steps": observed_steps,
        }
    )
    result = {
        "transient_failure": {
            "failures_injected": 2,
            "max_attempts": 3,
            "attempts_observed": lookup.attempts,
            "final_state": recovered,
        },
        "infinite_cycle": {
            "recursion_limit": recursion_limit,
            "observed_steps": observed_steps,
            "error_type": type(recursion_error).__name__,
            "error_message": str(recursion_error),
            "error_hidden": False,
        },
        "key_values": {
            "lookup_attempts": lookup.attempts,
            "lookup_recovered": recovered["status"] == "delayed",
            "recursion_limit": recursion_limit,
            "recursion_error": type(recursion_error).__name__,
        },
    }
    return result, events


def main() -> None:
    args = parser_for(LESSON, uses_model=False).parse_args()
    started = time.perf_counter()
    result, events = run_demo()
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
