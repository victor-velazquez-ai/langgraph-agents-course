from exercises.section_07.recovery import resume_refund


def test_restart_does_not_duplicate_effect(tmp_path) -> None:
    database = tmp_path / "recovery.sqlite"
    arguments = {
        "idempotency_key": "refund:MX-2048:INV-7781",
        "approved": True,
        "payload": {"amount_usd": 1850},
    }
    first = resume_refund(database, **arguments)
    second = resume_refund(database, **arguments)
    assert first["created"] is True
    assert second["created"] is False
    assert second["effect_count"] == 1
    assert "checkpoint_loaded" in second["audit"]
    assert "decision_approved" in second["audit"]
    assert "effect_created" in second["audit"]
