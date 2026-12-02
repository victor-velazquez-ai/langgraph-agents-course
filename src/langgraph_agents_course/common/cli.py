from __future__ import annotations

import argparse
from pathlib import Path

from .models import choose_provider


def parser_for(lesson: str, *, uses_model: bool) -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=f"Demo reproducible {lesson}")
    parser.add_argument(
        "--capture-dir", type=Path, default=Path("artifacts") / lesson
    )
    if uses_model:
        parser.add_argument(
            "--provider", choices=("anthropic", "openai", "ollama", "claude-sub")
        )
        parser.add_argument("--max-cost-usd", type=float, default=0.25)
    return parser


def resolve_provider(args: argparse.Namespace) -> None:
    if hasattr(args, "provider"):
        args.provider = choose_provider(args.provider)

