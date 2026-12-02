"""Ejercicio 5: fan-out/fan-in y evaluación con máximo de dos revisiones."""

from __future__ import annotations

from typing import Any


MAX_REVISIONS = 2


def dispatch(tasks: list[str]) -> list[dict[str, str]]:
    """Crea un payload acotado por worker, equivalente al argumento de Send."""
    return [{"task": task} for task in tasks]


def aggregate(outputs: list[dict[str, Any]]) -> dict[str, Any]:
    """Combina todos los resultados sin sobrescribir workers concurrentes."""
    return {
        "workers": len(outputs),
        "by_task": {item["task"]: item["result"] for item in outputs},
    }


def optimize(initial: str, evaluator: Any, rewriter: Any) -> dict[str, Any]:
    draft = initial
    history: list[dict[str, Any]] = []
    for revision in range(1, MAX_REVISIONS + 1):
        evaluation = evaluator(draft)
        history.append({"revision": revision, **evaluation})
        if evaluation["passed"]:
            return {"status": "approved", "draft": draft, "history": history}
        if revision < MAX_REVISIONS:
            draft = rewriter(draft, evaluation["feedback"])
    return {"status": "escalated", "draft": draft, "history": history}
