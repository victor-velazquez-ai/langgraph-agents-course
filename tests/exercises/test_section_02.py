import pytest

from exercises.section_02.core_workflow import (
    build_evidence_graph,
    build_finite_cycle,
    run_transient_lookup,
)


def test_parallel_evidence_is_not_lost():
    final = build_evidence_graph().invoke(
        {
            "case_id": "MX-EXERCISE-02",
            "delay_hours": 30,
            "sla_hours": 18,
            "evidence": [],
            "route": "new",
        }
    )

    assert set(final["evidence"]) == {
        "tracking:SHP-2051",
        "billing:INV-7784",
    }
    assert final["route"] == "escalate"


def test_sla_cycle_has_an_explicit_budget():
    final = build_finite_cycle().invoke(
        {
            "delay_hours": 30,
            "sla_hours": 18,
            "checks": 0,
            "max_checks": 2,
            "route": "new",
        }
    )

    assert final["checks"] == 2
    assert final["route"] == "escalated"


def test_transient_error_retries_only_within_limit():
    final, attempts = run_transient_lookup(failures=2, max_attempts=3)
    assert attempts == 3
    assert final == {"value": "ok", "attempts": 3}

    with pytest.raises(ConnectionError):
        run_transient_lookup(failures=3, max_attempts=3)
