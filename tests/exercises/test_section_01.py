from exercises.section_01.damaged_case import run_case


def test_damaged_case_reaches_end_without_external_effect():
    final = run_case("MX-EXERCISE-01", damage_reported=True)

    assert final["case_id"] == "MX-EXERCISE-01"
    assert final["status"] == "ready"
    assert final["decision"] == "request_documents"
    assert final["external_effect_executed"] is False
