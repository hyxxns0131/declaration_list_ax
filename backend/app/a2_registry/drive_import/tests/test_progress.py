from app.a2_registry.drive_import import progress


def test_progress_set_get_clear() -> None:
    assert progress.get("T")["stage"] == ""
    progress.set_progress("T", "download", 3, 10)
    assert progress.get("T") == {"stage": "download", "done": 3, "total": 10}
    progress.clear("T")
    assert progress.get("T") == {"stage": "", "done": 0, "total": 0}
