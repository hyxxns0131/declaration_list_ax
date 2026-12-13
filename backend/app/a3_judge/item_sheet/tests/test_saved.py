from pathlib import Path
from types import SimpleNamespace

import pytest

from app.a3_judge.item_sheet import saved


@pytest.fixture
def tmp_store(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(saved, "get_settings", lambda: SimpleNamespace(data_path=tmp_path))
    monkeypatch.setattr(saved, "make_name", lambda s, d, today=None: f"품목사항_{s}사_{d}")


def test_save_list_delete(tmp_store: None) -> None:
    a = saved.save("A", "d1", ["r1", "r2"])
    again = saved.save("A", "d1", ["r1", "r2"])  # 같은 신고건·같은 행 → 새로 쌓지 않음
    assert again["id"] == a["id"]
    saved.save("A", "d2", ["r3"])
    saved.save("B", "d9", ["r9"])
    assert {x["declaration_id"] for x in saved.list_saved("A")} == {"d1", "d2"}
    assert saved.delete(a["id"]) is True
    assert saved.delete(a["id"]) is False
    assert [x["declaration_id"] for x in saved.list_saved("A")] == ["d2"]
