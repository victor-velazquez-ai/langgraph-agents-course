"""Starter verificable con SQLite: la misma clave crea un solo efecto ficticio."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any


def _connect(path: Path) -> sqlite3.Connection:
    connection = sqlite3.connect(path)
    connection.execute(
        "CREATE TABLE IF NOT EXISTS effects ("
        "idempotency_key TEXT PRIMARY KEY, payload TEXT NOT NULL)"
    )
    connection.execute(
        "CREATE TABLE IF NOT EXISTS audit ("
        "sequence INTEGER PRIMARY KEY AUTOINCREMENT, event TEXT NOT NULL, "
        "idempotency_key TEXT NOT NULL)"
    )
    return connection


def resume_refund(
    database: Path,
    *,
    idempotency_key: str,
    approved: bool,
    payload: dict[str, Any],
) -> dict[str, Any]:
    with _connect(database) as connection:
        connection.execute(
            "INSERT INTO audit(event, idempotency_key) VALUES (?, ?)",
            ("checkpoint_loaded", idempotency_key),
        )
        connection.execute(
            "INSERT INTO audit(event, idempotency_key) VALUES (?, ?)",
            ("decision_approved" if approved else "decision_rejected", idempotency_key),
        )
        created = False
        if approved:
            cursor = connection.execute(
                "INSERT OR IGNORE INTO effects(idempotency_key, payload) VALUES (?, ?)",
                (idempotency_key, json.dumps(payload, sort_keys=True)),
            )
            created = cursor.rowcount == 1
        connection.execute(
            "INSERT INTO audit(event, idempotency_key) VALUES (?, ?)",
            ("effect_created" if created else "effect_not_created", idempotency_key),
        )
        effect_count = connection.execute(
            "SELECT COUNT(*) FROM effects WHERE idempotency_key = ?",
            (idempotency_key,),
        ).fetchone()[0]
        audit = [
            row[0] for row in connection.execute(
                "SELECT event FROM audit WHERE idempotency_key = ? ORDER BY sequence",
                (idempotency_key,),
            )
        ]
    return {"created": created, "effect_count": effect_count, "audit": audit}
