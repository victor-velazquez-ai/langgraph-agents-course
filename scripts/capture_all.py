from __future__ import annotations

import argparse
import ctypes
import json
import os
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path

from langgraph_agents_course.common.capture import versions
from langgraph_agents_course.common.config import get_settings
from langgraph_agents_course.common.models import model_identity


@dataclass(frozen=True)
class Lesson:
    lesson_id: str
    module: str
    uses_model: bool = False
    heavy: bool = False

    @property
    def section(self) -> str:
        return f"section-{int(self.lesson_id.split('-')[1]):02d}"


LESSONS = (
    Lesson("lg-1-1", "langgraph_agents_course.s01_graph_contract.lg_1_1"),
    Lesson("lg-2-1", "langgraph_agents_course.s02_core.lg_2_1"),
    Lesson("lg-2-2", "langgraph_agents_course.s02_core.lg_2_2"),
    Lesson("lg-2-3", "langgraph_agents_course.s02_core.lg_2_3", True),
    Lesson("lg-2-4", "langgraph_agents_course.s02_core.lg_2_4"),
    Lesson("lg-2-5", "langgraph_agents_course.s02_core.lg_2_5"),
    Lesson("lg-2-6", "langgraph_agents_course.s02_core.lg_2_6"),
    Lesson("lg-3-1", "langgraph_agents_course.s03_human_in_the_loop.lg_3_1"),
    Lesson("lg-3-2", "langgraph_agents_course.s03_human_in_the_loop.lg_3_2"),
    Lesson("lg-3-3", "langgraph_agents_course.s03_human_in_the_loop.lg_3_3"),
    Lesson("lg-4-1", "langgraph_agents_course.s04_memory.lg_4_1"),
    Lesson("lg-4-2", "langgraph_agents_course.s04_memory.lg_4_2", True),
    Lesson("lg-5-1", "langgraph_agents_course.s05_patterns.lg_5_1", True),
    Lesson("lg-5-2", "langgraph_agents_course.s05_patterns.lg_5_2", True),
    Lesson("lg-6-1", "langgraph_agents_course.s06_multi_agent.lg_6_1", True),
    Lesson("lg-6-2", "langgraph_agents_course.s06_multi_agent.lg_6_2", True),
    Lesson("lg-6-3", "langgraph_agents_course.s06_multi_agent.lg_6_3", True),
    Lesson("lg-6-4", "langgraph_agents_course.s06_multi_agent.lg_6_4", True),
    Lesson("lg-6-5", "langgraph_agents_course.s06_multi_agent.lg_6_5", True),
    Lesson(
        "lg-7-1",
        "langgraph_agents_course.s07_production.lg_7_1",
        heavy=True,
    ),
    Lesson("lg-7-2", "langgraph_agents_course.s07_production.lg_7_2", True),
)


def capture_dir(root: Path, lesson: Lesson, provider: str) -> Path:
    base = root / lesson.section / lesson.lesson_id
    return base / provider if lesson.uses_model else base


def available_memory_mb() -> int:
    if os.name == "nt":
        class MemoryStatus(ctypes.Structure):
            _fields_ = [
                ("length", ctypes.c_ulong),
                ("memory_load", ctypes.c_ulong),
                ("total_physical", ctypes.c_ulonglong),
                ("available_physical", ctypes.c_ulonglong),
                ("total_page_file", ctypes.c_ulonglong),
                ("available_page_file", ctypes.c_ulonglong),
                ("total_virtual", ctypes.c_ulonglong),
                ("available_virtual", ctypes.c_ulonglong),
                ("available_extended_virtual", ctypes.c_ulonglong),
            ]

        status = MemoryStatus()
        status.length = ctypes.sizeof(status)
        if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
            raise OSError("GlobalMemoryStatusEx falló")
        return int(status.available_physical / 1024 / 1024)
    page_size = os.sysconf("SC_PAGE_SIZE")
    available_pages = os.sysconf("SC_AVPHYS_PAGES")
    return int(page_size * available_pages / 1024 / 1024)


def wait_for_memory(minimum_mb: int = 3500) -> None:
    while True:
        available = available_memory_mb()
        if available > minimum_mb:
            print(f"RAM disponible: {available} MB", flush=True)
            return
        print(
            f"RAM disponible: {available} MB; se requieren >{minimum_mb}. "
            "Reintento en 60 s.",
            flush=True,
        )
        time.sleep(60)


def command_for(
    lesson: Lesson, provider: str, output_root: Path, max_cost_usd: float
) -> list[str]:
    relative_capture_dir = Path(
        os.path.relpath(capture_dir(output_root, lesson, provider), Path.cwd())
    )
    command = ["uv", "run", "--frozen", "python", "-m", lesson.module]
    if lesson.uses_model:
        effective_budget = 1.0 if provider == "claude-sub" else max_cost_usd
        command += [
            "--provider",
            provider,
            "--max-cost-usd",
            str(effective_budget),
        ]
    command += ["--capture-dir", str(relative_capture_dir)]
    return command


def command_version(command: list[str]) -> str:
    try:
        completed = subprocess.run(
            command,
            check=True,
            capture_output=True,
            text=True,
            timeout=10,
        )
        return (completed.stdout or completed.stderr).strip().splitlines()[0]
    except (OSError, subprocess.SubprocessError, IndexError):
        return "not-available"


def write_environment(root: Path, provider: str) -> None:
    identity = model_identity(provider)
    payload = {
        "captured_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "provider": provider,
        "requested_model": identity.model,
        "adapter": identity.adapter,
        "adapter_version": identity.adapter_version,
        "uv": command_version(["uv", "--version"]),
        "claude_code_cli": command_version(["claude", "--version"]),
        "postgres": {
            "image": os.getenv("MERIDIAN_POSTGRES_IMAGE", "postgres:16-alpine"),
            "digest": os.getenv("MERIDIAN_POSTGRES_IMAGE_DIGEST"),
        },
        "versions": versions(),
    }
    if provider == "ollama":
        try:
            ollama = model_identity("ollama")
            payload["ollama"] = {
                "version": command_version(["ollama", "--version"]),
                "model": ollama.model,
                "digest": ollama.digest,
            }
        except RuntimeError as exc:
            payload["ollama"] = {"status": "not-available", "error": str(exc)}
    root.mkdir(parents=True, exist_ok=True)
    (root / "environment.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def main() -> None:
    settings = get_settings()
    parser = argparse.ArgumentParser(
        description="Regenera secuencialmente las 21 capturas del curso"
    )
    parser.add_argument(
        "--provider",
        required=True,
        choices=("anthropic", "openai", "ollama", "claude-sub"),
    )
    parser.add_argument("--output-root", type=Path, default=settings.video_asset_dir)
    parser.add_argument("--max-cost-usd", type=float, default=0.25)
    parser.add_argument(
        "--max-total-cost-usd",
        type=float,
        default=float(os.getenv("RECORDING_BUDGET_USD", "5.00")),
    )
    parser.add_argument(
        "--only",
        nargs="+",
        metavar="LESSON_ID",
        help="Ejecuta solo estos IDs; admite espacios o valores separados por coma.",
    )
    parser.add_argument("--lesson", action="append", dest="legacy_lesson_ids", help=argparse.SUPPRESS)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    if args.provider == "anthropic" and not os.getenv("ANTHROPIC_API_KEY"):
        parser.error("ANTHROPIC_API_KEY debe existir en el entorno del proceso.")
    if args.provider == "openai" and not os.getenv("OPENAI_API_KEY"):
        parser.error("OPENAI_API_KEY debe existir en el entorno del proceso.")

    requested = {
        lesson_id
        for value in [*(args.only or []), *(args.legacy_lesson_ids or [])]
        for lesson_id in value.split(",")
        if lesson_id
    }
    selected = [
        lesson
        for lesson in LESSONS
        if not requested or lesson.lesson_id in requested
    ]
    unknown = requested - {lesson.lesson_id for lesson in LESSONS}
    if unknown:
        parser.error(f"Lecciones desconocidas: {', '.join(sorted(unknown))}")
    projected = sum(
        args.max_cost_usd
        for lesson in selected
        if lesson.uses_model and args.provider in {"anthropic", "openai"}
    )
    if projected > args.max_total_cost_usd:
        parser.error(
            f"El máximo proyectado USD {projected:.2f} excede el techo total "
            f"USD {args.max_total_cost_usd:.2f}."
        )

    total_api_cost = 0.0
    for index, lesson in enumerate(selected, start=1):
        command = command_for(
            lesson, args.provider, args.output_root, args.max_cost_usd
        )
        print(
            f"[{index}/{len(selected)}] {lesson.lesson_id}: "
            f"{subprocess.list2cmdline(command)}",
            flush=True,
        )
        if not args.dry_run:
            if lesson.uses_model or lesson.heavy:
                wait_for_memory()
            subprocess.run(command, check=True)
            cost_path = capture_dir(args.output_root, lesson, args.provider) / "cost.json"
            if cost_path.exists():
                cost = json.loads(cost_path.read_text(encoding="utf-8"))
                total_api_cost += float(cost.get("total_cost_usd", 0.0) or 0.0)
                if total_api_cost > args.max_total_cost_usd:
                    raise RuntimeError(
                        f"Las capturas excedieron USD {args.max_total_cost_usd:.2f}."
                    )
    if not args.dry_run:
        write_environment(args.output_root, args.provider)
        print(
            f"Costo API registrado: USD {total_api_cost:.6f} / "
            f"{args.max_total_cost_usd:.2f}",
            flush=True,
        )


if __name__ == "__main__":
    main()
