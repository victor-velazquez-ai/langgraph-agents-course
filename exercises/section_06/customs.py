"""Starter: agrega aduanas sin filtrar estado privado ni crear ciclos."""

from __future__ import annotations

from typing import Any


PUBLIC_CUSTOMS_KEYS = {"case_id", "shipment_id", "origin", "destination", "documents"}


def customs_context(case: dict[str, Any]) -> dict[str, Any]:
    return {key: case[key] for key in PUBLIC_CUSTOMS_KEYS if key in case}


def supervisor_delegate(request: str) -> str:
    normalized = request.casefold()
    if "aduana" in normalized or "customs" in normalized:
        return "customs"
    return "tracking"


def safe_delegation_route(route: list[str], max_hops: int = 4) -> dict[str, Any]:
    seen: set[str] = set()
    accepted: list[str] = []
    for agent in route:
        if agent in seen or len(accepted) >= max_hops:
            return {"status": "escalated", "route": accepted}
        seen.add(agent)
        accepted.append(agent)
    return {"status": "completed", "route": accepted}
