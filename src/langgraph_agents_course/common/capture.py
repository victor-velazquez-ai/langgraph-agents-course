from __future__ import annotations

import hashlib
import importlib.metadata
import json
import os
import platform
import re
import time
from pathlib import Path
from typing import Any, Iterable

from .data import DATA_DIR
from .models import ModelIdentity


PACKAGES = (
    "langgraph",
    "langgraph-prebuilt",
    "langchain",
    "langchain-core",
    "langchain-anthropic",
    "langchain-openai",
    "langchain-ollama",
    "langgraph-checkpoint",
    "langgraph-checkpoint-sqlite",
    "langgraph-checkpoint-postgres",
    "embedded-postgres",
    "pgserver",
    "psycopg",
    "psycopg-binary",
    "langgraph-cli",
    "langsmith",
    "pydantic",
    "langchain-claude-agent-sdk",
    "langchain-claude-code",
)

SECRET_PATTERNS = (
    re.compile(r"sk-ant-[A-Za-z0-9_-]{12,}"),
    re.compile(r"sk-[A-Za-z0-9_-]{12,}"),
    re.compile(r"(?:ANTHROPIC|OPENAI)_API_KEY\s*=\s*\S+"),
)


def _assert_no_secret(text: str) -> None:
    for name in ("ANTHROPIC_API_KEY", "OPENAI_API_KEY"):
        secret = os.getenv(name)
        if secret and secret in text:
            raise RuntimeError("La captura contenía una clave activa y fue rechazada.")
    if any(pattern.search(text) for pattern in SECRET_PATTERNS):
        raise RuntimeError("La captura parece contener un secreto y fue rechazada.")


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    digest.update(path.read_bytes())
    return digest.hexdigest()


def versions() -> dict[str, str]:
    result = {"python": platform.python_version()}
    for name in PACKAGES:
        try:
            result[name] = importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError:
            result[name] = "not-installed"
    return result


def save_capture(
    *,
    capture_dir: Path,
    lesson: str,
    command: str,
    result: dict[str, Any],
    events: Iterable[dict[str, Any]],
    identity: ModelIdentity,
    cost: dict[str, Any],
    started_at: float,
    data_files: Iterable[str] = (),
    stdout_text: str | None = None,
    ansi_text: str | None = None,
    extra_metadata: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Escribe el contrato de captura sin alterar la salida observada."""
    capture_dir.mkdir(parents=True, exist_ok=True)
    version_map = versions()
    hashes = {
        name: sha256(DATA_DIR / name)
        for name in data_files
    }
    run = {
        "lesson": lesson,
        "date": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "command": command,
        "provider": identity.provider,
        "model": identity.model,
        "model_digest": identity.digest,
        "adapter": identity.adapter,
        "adapter_version": identity.adapter_version,
        "elapsed_seconds": round(time.perf_counter() - started_at, 3),
        "fictional_data": True,
        "data_sha256": hashes,
        "key_values": result.get("key_values", {}),
        "result": result,
        **(extra_metadata or {}),
    }
    stdout = stdout_text or (json.dumps(run, ensure_ascii=False, indent=2) + "\n")
    serialized_run = json.dumps(run, ensure_ascii=False, indent=2) + "\n"
    serialized_cost = json.dumps(cost, ensure_ascii=False, indent=2) + "\n"
    serialized_events = [json.dumps(event, ensure_ascii=False) for event in events]
    for content in (command, stdout, ansi_text or stdout, serialized_run, serialized_cost, *serialized_events):
        _assert_no_secret(content)
    (capture_dir / "command.txt").write_text(command + "\n", encoding="utf-8")
    (capture_dir / "stdout.txt").write_text(stdout, encoding="utf-8")
    # Conserva exactamente lo mostrado en terminal. Si el demo añadió escapes
    # ANSI llegan por ``ansi_text``; nunca se inventan colores editorialmente.
    (capture_dir / "terminal.ansi").write_text(
        ansi_text if ansi_text is not None else stdout,
        encoding="utf-8",
    )
    with (capture_dir / "events.jsonl").open("w", encoding="utf-8", newline="\n") as file:
        for event in serialized_events:
            file.write(event + "\n")
    (capture_dir / "run.json").write_text(
        serialized_run, encoding="utf-8"
    )
    (capture_dir / "cost.json").write_text(
        serialized_cost, encoding="utf-8"
    )
    version_lines = [f"{name}=={value}" for name, value in version_map.items()]
    (capture_dir / "versions.txt").write_text(
        "\n".join(version_lines) + "\n", encoding="utf-8"
    )
    print(stdout, end="")
    return run


def cli_command(module: str, args: Any) -> str:
    parts = ["uv", "run", "--frozen", "python", "-m", module]
    if getattr(args, "provider", None):
        parts += ["--provider", args.provider]
    if getattr(args, "max_cost_usd", None) is not None:
        parts += ["--max-cost-usd", str(args.max_cost_usd)]
    parts += ["--capture-dir", str(args.capture_dir)]
    return " ".join(parts)


def deterministic_identity() -> ModelIdentity:
    return ModelIdentity("none", "deterministic", None)

