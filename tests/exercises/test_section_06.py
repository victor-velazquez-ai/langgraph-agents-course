from exercises.section_06.customs import (
    customs_context,
    safe_delegation_route,
    supervisor_delegate,
)


def test_supervisor_can_delegate_to_customs() -> None:
    assert supervisor_delegate("Faltan documentos de aduana") == "customs"


def test_customs_contract_drops_private_keys() -> None:
    case = {
        "case_id": "MX-3001",
        "shipment_id": "SHP-3001",
        "origin": "MX",
        "destination": "US",
        "documents": ["commercial_invoice"],
        "private_notes": "no compartir",
    }
    assert "private_notes" not in customs_context(case)


def test_circular_delegation_is_cut() -> None:
    result = safe_delegation_route(["supervisor", "customs", "billing", "customs"])
    assert result["status"] == "escalated"
    assert result["route"] == ["supervisor", "customs", "billing"]
