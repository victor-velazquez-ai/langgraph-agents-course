"""Ejercicio: namespaces de cliente y contrato mínimo de un resumen."""

from __future__ import annotations

from typing import Any

from langgraph.store.memory import InMemoryStore


def remember_channel(
    store: InMemoryStore,
    *,
    customer_id: str,
    channel: str,
    source: str,
) -> None:
    namespace = ("customers", customer_id, "preferences")
    store.put(
        namespace,
        "preferred_channel",
        {"channel": channel, "source": source},
    )


def recall_channel(store: InMemoryStore, *, customer_id: str) -> dict | None:
    namespace = ("customers", customer_id, "preferences")
    items = store.search(namespace)
    return items[0].value if items else None


def missing_canonical_facts(summary: str, facts: dict[str, Any]) -> list[str]:
    """El resumen es válido solo si conserva cada valor canónico exigido."""
    return [name for name, value in facts.items() if str(value) not in summary]
