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


def test_mark_stale_prefixes_gone_declarations(tmp_path, monkeypatch):
    """12/01: 없어진 신고건의 시트 이름 앞에 '(전) '. 지우지 않고, 한 번만."""
    from types import SimpleNamespace

    monkeypatch.setattr(g, "_cache_path", lambda: tmp_path / "item_sheets.json")
    g._remember("A-D001", "F", "S1", "u")
    g._remember("A-D002", "F", "S2", "u")
    monkeypatch.setattr(
        g, "_declarations", lambda sid: [(1, SimpleNamespace(declaration_id="A-D001"), [])]
    )
    renamed = []

    def fake_call(method, url, headers, **kw):
        if method == "GET":
            return {"name": "품목사항_A사_신고건2_20261201", "trashed": False}
        renamed.append(kw["json"]["name"])
        return {"id": "S2"}

    monkeypatch.setattr(g, "_call", fake_call)
    assert g.mark_stale("A", {}) == 1
    assert renamed == ["(전) 품목사항_A사_신고건2_20261201"]
    assert g.mark_stale("A", {}) == 0  # 두 번째는 그대로
