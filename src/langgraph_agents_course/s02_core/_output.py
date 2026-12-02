from __future__ import annotations

import json
from typing import Any

from ..common.capture import cli_command


def terminal_outputs(lesson: str, result: dict[str, Any]) -> tuple[str, str]:
    """Genera stdout legible y una captura ANSI a partir del mismo resultado."""
    body = json.dumps(result, ensure_ascii=False, indent=2)
    plain = f"{lesson} · Meridian Logistics (datos ficticios)\n{body}\n"
    ansi = (
        f"\x1b[1;36m{lesson}\x1b[0m · "
        f"\x1b[33mMeridian Logistics (datos ficticios)\x1b[0m\n{body}\n"
    )
    return plain, ansi


def frozen_command(module: str, args: Any) -> str:
    """Conserva el comando común y deja explícito que el lock no cambia."""
    return cli_command(module, args).replace("uv run python", "uv run --frozen python", 1)
