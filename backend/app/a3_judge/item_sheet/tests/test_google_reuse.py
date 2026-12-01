"""12/01: 같은 신고건은 같은 구글 시트를 덮어쓴다(새로 쌓지 않음). 구글 호출은 가짜로 바꿔 확인."""

from app.a3_judge.item_sheet import google_sheet as g


def test_same_declaration_reuses_sheet(tmp_path, monkeypatch):
    monkeypatch.setattr(g, "_cache_path", lambda: tmp_path / "item_sheets.json")
    calls = []

    def fake_call(method, url, headers, **kw):
        calls.append((method, url))
        if method == "PATCH":
            return {"id": "S1", "webViewLink": "u", "trashed": False}
        return {"id": "S1", "webViewLink": "u"}

    monkeypatch.setattr(g, "_call", fake_call)
    assert g._reuse("A-D001", "F", "t", {}) == ("", "")  # 처음엔 없음
    g._remember("A-D001", "F", "S1", "u")
    assert g._reuse("A-D001", "F", "t2", {}) == ("S1", "u")  # 두 번째는 같은 시트(이름만 바꿈)
    assert calls == [("PATCH", f"{g.DRIVE_FILES}/S1")]
    assert g._reuse("A-D001", "다른폴더", "t", {}) == ("", "")  # 폴더가 바뀌면 새로
