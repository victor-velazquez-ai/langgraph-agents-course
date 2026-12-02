from __future__ import annotations

import argparse
import json
from pathlib import Path


REQUIRED = {
    "command.txt",
    "stdout.txt",
    "terminal.ansi",
    "events.jsonl",
    "run.json",
    "cost.json",
    "versions.txt",
}


def validate_capture(directory: Path) -> list[str]:
    errors: list[str] = []
    present = {path.name for path in directory.iterdir() if path.is_file()}
    missing = REQUIRED - present
    if missing:
        errors.append(f"{directory}: faltan {', '.join(sorted(missing))}")
        return errors
    try:
        run = json.loads((directory / "run.json").read_text(encoding="utf-8"))
        cost = json.loads((directory / "cost.json").read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return [f"{directory}: JSON inválido: {exc}"]
    if not run.get("lesson") or not run.get("command"):
        errors.append(f"{directory}: run.json no declara lesson/command")
    if run.get("provider") not in {"none", "anthropic", "ollama", "claude-sub"}:
        errors.append(f"{directory}: proveedor desconocido {run.get('provider')!r}")
    if run.get("fictional_data") is not True:
        errors.append(f"{directory}: falta fictional_data=true")
    if "call_count" not in cost and run.get("provider") != "none":
        errors.append(f"{directory}: cost.json no declara call_count")
    for number, line in enumerate(
        (directory / "events.jsonl").read_text(encoding="utf-8").splitlines(), 1
    ):
        try:
            json.loads(line)
        except json.JSONDecodeError as exc:
            errors.append(f"{directory}/events.jsonl:{number}: {exc}")
    command = (directory / "command.txt").read_text(encoding="utf-8")
    if "C:\\Users\\" in command or "C:/Users/" in command:
        errors.append(f"{directory}: command.txt expone ruta absoluta de usuario")
    return errors


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path, nargs="?", default=Path("artifacts"))
    parser.add_argument("--allow-empty", action="store_true")
    args = parser.parse_args()
    captures = sorted({path.parent for path in args.root.rglob("run.json")})
    if not captures and not args.allow_empty:
        raise SystemExit(f"No se encontraron capturas en {args.root}")
    errors = [error for capture in captures for error in validate_capture(capture)]
    if errors:
        print("\n".join(f"ERROR: {error}" for error in errors))
        raise SystemExit(1)
    print(f"Capturas válidas: {len(captures)}")


if __name__ == "__main__":
    main()
