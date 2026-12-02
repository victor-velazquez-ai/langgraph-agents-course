"""Ejercicio 7: un efecto se identifica con una clave estable."""

from __future__ import annotations

from typing import Any


def record_refund(ledger: dict[str, dict[str, Any]], operation: dict[str, Any]) -> dict[str, Any]:
    key = operation["idempotency_key"]
    if key in ledger:
        return {"created": False, "record": ledger[key]}
    record = {
        "checkpoint_id": operation["checkpoint_id"],
        "decision": operation["decision"],
        "amount_usd": operation["amount_usd"],
        "result": "recorded" if operation["decision"] == "approved" else "rejected",
    }
    ledger[key] = record
    return {"created": True, "record": record}
