"""서류 대조 AI 분석은 같은 값이면 다시 부르지 않는다(새로고침 속도, 11/30 측정). 가짜 AI만."""

import pytest

from app.a1_history.crosscheck import ai_check
from app.core.schema.history import HistoryRow


@pytest.fixture()
def db(tmp_path, monkeypatch):
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("LOCAL_DB_PATH", str(tmp_path / "t.db"))
    from app.core.config import get_settings
    from app.core.storage import local_db

    get_settings.cache_clear()
    local_db.migrate()
    yield
    get_settings.cache_clear()


def _items(ci: float) -> list:
    row = HistoryRow(row_id="r1", shipper_id="A", model="M1")
    it = {
        "item": "카톤 수",
        "CI": ci,
        "PL": 9,
        "BL": None,
        "sheet": None,
        "code_different": ci != 9,
    }
    return [(row, [it])]


def test_same_inputs_reuse_analysis(db, monkeypatch):
    calls: list[int] = []

    def fake(prompt, version, inputs, schema, mask_names=None, images=None):
        calls.append(1)
        return ai_check.AiOut(items=[ai_check.AiItem(key="r1|카톤 수", same=False, what="다름")])

    monkeypatch.setattr(ai_check.llm, "send_allowed", lambda: True)
    monkeypatch.setattr(ai_check.llm, "call_structured", fake)
    first = ai_check.analyze(_items(8), [], [])
    again = ai_check.analyze(_items(8), [], [])
    assert first == again and first["r1"]["카톤 수"]["what"] == "다름"
    assert len(calls) == 1  # 같은 값이면 OpenAI를 다시 부르지 않음
    ai_check.analyze(_items(7), [], [])
    assert len(calls) == 2  # 값이 바뀌면 다시 분석
