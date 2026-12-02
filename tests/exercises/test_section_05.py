from exercises.section_05.patterns import MAX_REVISIONS, aggregate, dispatch, optimize


def test_fan_out_y_fan_in_conservan_todos_los_workers() -> None:
    tasks = ["tracking", "billing", "communication"]
    assert dispatch(tasks) == [{"task": task} for task in tasks]
    merged = aggregate(
        [{"task": task, "result": f"ok:{task}"} for task in tasks]
    )
    assert merged["workers"] == 3
    assert set(merged["by_task"]) == set(tasks)


def test_optimizer_termina_en_dos_revisiones() -> None:
    def evaluator(draft: str) -> dict:
        return {"passed": "aprobación" in draft, "feedback": ["menciona aprobación"]}

    result = optimize("borrador", evaluator, lambda draft, _: draft + " con aprobación")
    assert result["status"] == "approved"
    assert len(result["history"]) <= MAX_REVISIONS
