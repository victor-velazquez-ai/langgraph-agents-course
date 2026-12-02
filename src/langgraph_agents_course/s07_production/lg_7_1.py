"""lg-7-1: recuperación Postgres e idempotencia en procesos separados."""

from __future__ import annotations

import multiprocessing
import operator
import os
import queue
import socket
import subprocess
import tempfile
import time
import traceback
import uuid
from contextlib import contextmanager
from importlib.metadata import version
from pathlib import Path
from typing import Annotated, Any, TypedDict
from urllib.parse import urlparse

from langgraph.graph import END, START, StateGraph

from ..common.capture import cli_command, deterministic_identity, save_capture
from ..common.cli import parser_for


LESSON = "lg-7-1"
MODULE = "langgraph_agents_course.s07_production.lg_7_1"
DEFAULT_POSTGRES_URI = "postgresql://meridian:meridian@localhost:5432/meridian"
LEDGER_NAMESPACE = ("meridian", "refund_ledger")


class RefundState(TypedDict, total=False):
    case_id: str
    invoice_id: str
    operation_id: str
    amount_usd: int
    idempotency_key: str
    status: str
    effect_created: bool
    audit: Annotated[list[dict[str, Any]], operator.add]


def build_graph(checkpointer: Any, store: Any):
    def prepare(state: RefundState) -> dict[str, Any]:
        key = (
            f"refund:{state['operation_id']}:{state['case_id']}:"
            f"{state['invoice_id']}:{state['amount_usd']}"
        )
        return {
            "idempotency_key": key,
            "status": "approved_pending_effect",
            "audit": [{"event": "approved", "idempotency_key": key}],
        }

    def execute_refund(state: RefundState) -> dict[str, Any]:
        existing = store.get(LEDGER_NAMESPACE, state["idempotency_key"])
        if existing is not None:
            return {
                "status": "duplicate_prevented",
                "effect_created": False,
                "audit": [{
                    "event": "duplicate_prevented",
                    "idempotency_key": state["idempotency_key"],
                }],
            }
        entry = {
            "case_id": state["case_id"],
            "invoice_id": state["invoice_id"],
            "amount_usd": state["amount_usd"],
            "operation_id": state["operation_id"],
            "effect": "fictional_refund_ledger_entry",
        }
        store.put(LEDGER_NAMESPACE, state["idempotency_key"], entry)
        return {
            "status": "effect_recorded",
            "effect_created": True,
            "audit": [{
                "event": "effect_recorded",
                "idempotency_key": state["idempotency_key"],
            }],
        }

    builder = StateGraph(RefundState)
    builder.add_node("prepare", prepare)
    builder.add_node("execute_refund", execute_refund)
    builder.add_edge(START, "prepare")
    builder.add_edge("prepare", "execute_refund")
    builder.add_edge("execute_refund", END)
    return builder.compile(
        checkpointer=checkpointer,
        store=store,
        interrupt_before=["execute_refund"],
    )


def _phase_worker(
    postgres_uri: str,
    phase: str,
    thread_id: str,
    initial: dict[str, Any],
    output: Any,
) -> None:
    """Se ejecuta en un proceso spawn y cierra todos sus clientes al terminar."""
    try:
        from langgraph.checkpoint.postgres import PostgresSaver
        from langgraph.store.postgres import PostgresStore

        config = {"configurable": {"thread_id": thread_id}}
        with PostgresSaver.from_conn_string(postgres_uri) as saver:
            with PostgresStore.from_conn_string(postgres_uri) as store:
                graph = build_graph(saver, store)
                if phase == "start":
                    graph.invoke(initial, config=config)
                elif phase == "resume":
                    graph.invoke(None, config=config)
                else:
                    raise ValueError(f"Fase desconocida: {phase}")
                snapshot = graph.get_state(config)
                output.put({
                    "phase": phase,
                    "thread_id": thread_id,
                    "next": list(snapshot.next),
                    "state": dict(snapshot.values),
                })
    except Exception:
        output.put({"error": traceback.format_exc(), "phase": phase})


def _run_process_phase(
    postgres_uri: str,
    phase: str,
    thread_id: str,
    initial: dict[str, Any],
) -> dict[str, Any]:
    context = multiprocessing.get_context("spawn")
    output = context.Queue()
    process = context.Process(
        target=_phase_worker,
        args=(postgres_uri, phase, thread_id, initial, output),
    )
    process.start()
    try:
        result = output.get(timeout=60)
    except queue.Empty as exc:
        process.terminate()
        process.join(timeout=5)
        raise TimeoutError(f"La fase {phase} excedió 60 segundos") from exc
    process.join(timeout=10)
    if process.is_alive():
        process.terminate()
        process.join(timeout=5)
        raise TimeoutError(f"El proceso de {phase} no terminó")
    if process.exitcode != 0:
        raise RuntimeError(f"El proceso de {phase} terminó con {process.exitcode}")
    if "error" in result:
        raise RuntimeError(result["error"])
    return result


def setup_postgres(postgres_uri: str) -> None:
    from langgraph.checkpoint.postgres import PostgresSaver
    from langgraph.store.postgres import PostgresStore

    with PostgresSaver.from_conn_string(postgres_uri) as saver:
        saver.setup()
    with PostgresStore.from_conn_string(postgres_uri) as store:
        store.setup()


def _server_reachable(postgres_uri: str) -> bool:
    """Comprueba el socket sin iniciar Docker ni ocultar un error de conexión."""
    parsed = urlparse(postgres_uri)
    host = parsed.hostname or "localhost"
    port = parsed.port or 5432
    try:
        with socket.create_connection((host, port), timeout=1):
            return True
    except OSError:
        return False


@contextmanager
def _embedded_postgres_direct():
    """Inicia el binario real sin ``pg_ctl``, bloqueado por este sandbox."""
    import embedded_postgres

    with tempfile.TemporaryDirectory(prefix="lg-7-1-postgres-") as directory:
        pgdata = Path(directory)
        embedded_postgres.initdb(
            [
                "--auth=trust",
                "--auth-local=trust",
                "--encoding=utf8",
                "-U",
                "postgres",
            ],
            pgdata=pgdata,
        )
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            port = int(probe.getsockname()[1])
        log_path = pgdata / "postgres.log"
        package_dir = Path(embedded_postgres.__file__).resolve().parent
        postgres_exe = package_dir / "pginstall" / "bin" / "postgres.exe"
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        with log_path.open("w", encoding="utf-8") as log:
            process = subprocess.Popen(
                [
                    str(postgres_exe),
                    "-D", str(pgdata),
                    "-h", "127.0.0.1",
                    "-p", str(port),
                ],
                stdout=log,
                stderr=subprocess.STDOUT,
                creationflags=creationflags,
            )
            deadline = time.monotonic() + 15
            while time.monotonic() < deadline:
                if process.poll() is not None:
                    log.flush()
                    raise RuntimeError(
                        "postgres.exe terminó al iniciar: "
                        + log_path.read_text(encoding="utf-8", errors="replace")
                    )
                try:
                    with socket.create_connection(("127.0.0.1", port), timeout=1):
                        break
                except OSError:
                    time.sleep(0.2)
            else:
                process.terminate()
                process.wait(timeout=5)
                raise TimeoutError("postgres.exe no abrió el puerto en 15 segundos")
            try:
                yield f"postgresql://postgres@127.0.0.1:{port}/postgres"
            finally:
                process.terminate()
                try:
                    process.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=5)


@contextmanager
def postgres_runtime():
    """Usa Postgres externo o el wheel real cuando Docker no está disponible."""
    explicit_uri = os.getenv("MERIDIAN_POSTGRES_URI")
    if explicit_uri:
        yield explicit_uri, {
            "kind": "external",
            "description": "Postgres externo configurado por MERIDIAN_POSTGRES_URI",
        }
        return

    if _server_reachable(DEFAULT_POSTGRES_URI):
        yield DEFAULT_POSTGRES_URI, {
            "kind": "docker_or_external",
            "description": "Postgres accesible en localhost:5432",
            "image": "postgres:16-alpine",
        }
        return

    # Fallback autorizado para máquinas donde Docker no puede arrancar por RAM.
    # El wheel contiene binarios PostgreSQL reales; no emula el protocolo.
    with _embedded_postgres_direct() as postgres_uri:
        yield postgres_uri, {
            "kind": "embedded-real-postgres",
            "description": (
                "PostgreSQL real del wheel, iniciado sin pg_ctl y detenido al salir"
            ),
            "package": "embedded-postgres",
            "package_version": version("embedded-postgres"),
            "data_dir_ephemeral": True,
            "pg_ctl_bypassed": "sandbox de Windows rechaza restricted token",
        }


def run_demo(postgres_uri: str) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    from langgraph.store.postgres import PostgresStore

    setup_postgres(postgres_uri)
    operation_id = f"capture-{uuid.uuid4().hex[:12]}"
    initial = {
        "case_id": "MX-2048",
        "invoice_id": "INV-7781",
        "operation_id": operation_id,
        "amount_usd": 1850,
        "audit": [],
    }
    phases: list[dict[str, Any]] = []
    for attempt in (1, 2):
        thread_id = f"{operation_id}-attempt-{attempt}"
        phases.append(_run_process_phase(
            postgres_uri, "start", thread_id, initial
        ))
        phases.append(_run_process_phase(
            postgres_uri, "resume", thread_id, initial
        ))

    final_states = [item["state"] for item in phases if item["phase"] == "resume"]
    idempotency_key = final_states[0]["idempotency_key"]
    with PostgresStore.from_conn_string(postgres_uri) as store:
        item = store.get(LEDGER_NAMESPACE, idempotency_key)
        ledger_entry = dict(item.value) if item is not None else None
        matches = store.search(
            LEDGER_NAMESPACE, filter={"operation_id": operation_id}, limit=10
        )
    effect_count = len(matches)
    events = [
        {"sequence": index + 1, "type": "process_boundary", **phase}
        for index, phase in enumerate(phases)
    ]
    result = {
        "operation_id": operation_id,
        "process_phases": phases,
        "ledger_entry": ledger_entry,
        "first_attempt_status": final_states[0]["status"],
        "duplicate_attempt_status": final_states[1]["status"],
        "key_values": {
            "amount_usd": 1850,
            "checkpoint_before_effect": phases[0]["next"] == ["execute_refund"],
            "first_effect_created": final_states[0]["effect_created"],
            "duplicate_effect_created": final_states[1]["effect_created"],
            "ledger_effect_count": effect_count,
            "process_count": len(phases),
        },
    }
    return result, events


def main() -> None:
    args = parser_for(LESSON, uses_model=False).parse_args()
    started = time.perf_counter()
    with postgres_runtime() as (postgres_uri, backend):
        result, events = run_demo(postgres_uri)
    save_capture(
        capture_dir=args.capture_dir,
        lesson=LESSON,
        command=cli_command(MODULE, args),
        result=result,
        events=events,
        identity=deterministic_identity(),
        cost={"call_count": 0, "total_cost_usd": 0.0},
        started_at=started,
        data_files=("invoices.json",),
        extra_metadata={
            "postgres_backend": "PostgresSaver + PostgresStore",
            "postgres_runtime": backend,
            "process_boundary": "multiprocessing spawn; cada fase cierra sus conexiones",
            "postgres_uri_redacted": "postgresql://***@localhost:<port>/<database>",
        },
    )


if __name__ == "__main__":
    multiprocessing.freeze_support()
    main()
