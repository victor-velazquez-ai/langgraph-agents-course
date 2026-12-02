from __future__ import annotations

import json
from pathlib import Path
from typing import Any


REPO = Path(__file__).resolve().parents[3]
DATA_DIR = REPO / "data" / "meridian"


def load_data(name: str) -> list[dict[str, Any]]:
    """Lee uno de los datasets sintéticos de Meridian."""
    return json.loads((DATA_DIR / name).read_text(encoding="utf-8"))


def by_id(name: str, field: str, value: str) -> dict[str, Any]:
    for item in load_data(name):
        if item[field] == value:
            return item
    raise KeyError(f"No existe {field}={value} en {name}")

