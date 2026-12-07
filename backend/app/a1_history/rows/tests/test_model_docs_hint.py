"""검역 리스트 검수 패널 '필요한 것' 힌트(_model_docs_hint): 실적접수번호도 넘기는지. 드라이브 없이 가짜 함수, 가상 값."""

from app.a1_history.rows import service as rows
from app.a3_judge.model_docs import service as model_docs
from app.core.schema.history import C_MATERIAL, C_RECORD, HistoryRow


def _row(model: str, record: str) -> HistoryRow:
    r = HistoryRow(row_id="r1", shipper_id="B", model=model)
    r.set_ai(C_MATERIAL, None)
    r.cells[C_MATERIAL].flag = "need_input"
    if record:
        r.set_ai(C_RECORD, record)
    return r


def _spy(monkeypatch):
    calls = []

    def fake(shipper_id, model, record_no="", name_en=""):
        calls.append((shipper_id, model, record_no))
        return {
            "ok": True,
            "path": "B기업/현품사진 및 한글표시 사항/202600000101",
            "files": [{"name": "a.pdf"}],
        }

    monkeypatch.setattr(model_docs, "find_model_docs", fake)
    return calls


def test_hint_passes_record_number(monkeypatch):
    calls = _spy(monkeypatch)
    got = rows._model_docs_hint(_row("DEMO-M01", "202600000101 (2026.01.02)"))
    assert calls == [("B", "DEMO-M01", "202600000101 (2026.01.02)")]
    assert got == {"path": "B기업/현품사진 및 한글표시 사항/202600000101", "files": ["a.pdf"]}


def test_hint_with_record_only(monkeypatch):
    calls = _spy(monkeypatch)
    assert rows._model_docs_hint(_row("", "202600000101")) is not None
    assert calls == [("B", "", "202600000101")]


def test_no_hint_without_numbers_or_when_material_known(monkeypatch):
    calls = _spy(monkeypatch)
    assert rows._model_docs_hint(_row("", "")) is None
    done = _row("DEMO-M01", "202600000101")
    done.cells[C_MATERIAL].final_value = "폴리프로필렌"
    assert rows._model_docs_hint(done) is None
    assert calls == []
