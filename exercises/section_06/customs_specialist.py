"""Ejercicio 6: contrato mínimo del especialista de aduanas."""

from __future__ import annotations

from typing import Any


PUBLIC_CUSTOMS_KEYS = {"case_id", "origin", "destination", "commodity", "status"}
MAX_DELEGATIONS = 3


def customs_context(case_record: dict[str, Any]) -> dict[str, Any]:
    return {key: case_record[key] for key in PUBLIC_CUSTOMS_KEYS if key in case_record}


def delegate(path: list[str], specialist: str) -> dict[str, Any]:
    if specialist in path or len(path) >= MAX_DELEGATIONS:
        return {"status": "escalated", "reason": "circular_or_over_budget", "path": path}
    return {"status": "delegated", "path": [*path, specialist]}
