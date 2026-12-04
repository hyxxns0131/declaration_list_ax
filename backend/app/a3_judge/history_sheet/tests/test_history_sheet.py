from app.a3_judge.history_sheet.service import NOTICE, build_values
from app.core.schema.history import COLUMNS, HistoryRow


def _row(rid: str, bl: str) -> HistoryRow:
    r = HistoryRow(row_id=rid, shipper_id="A")
    r.set_ai("B/L Number", bl)
    return r


def test_build_values_blank_row_between_declarations_and_final_first():
    a, b, c = _row("a", "BL1"), _row("b", "BL2"), _row("c", "BL3")
    b.cells["B/L Number"].final_value = "BL2-고침"
    vals = build_values("A", [a, b, c], [["a"], ["b"]], "2026-12-01 10:00")
    assert vals[0][0].startswith(NOTICE)
    assert vals[1] == ["신고건-순번", *COLUMNS]
    assert vals[2][:2] == ["1", "BL1"]
    assert vals[3] == []  # 신고건 경계
    assert vals[4][:2] == ["2", "BL2-고침"]  # 확정 값 우선
    assert vals[5] == [] and vals[6][:2] == ["", "BL3"]  # 신고건 밖 행은 맨 뒤


def test_group_label_column_for_multi_row_declaration():
    """12/04 피드백: 한 신고건에 여러 행이면 맨 앞 열로 구별(3-1, 3-2)."""
    a, b, c = _row("a", "BL1"), _row("b", "BL1"), _row("c", "BL2")
    vals = build_values("A", [a, b, c], [["c"], ["a", "b"]], "t")
    assert [v[0] for v in vals[2:] if v] == ["1", "2-1", "2-2"]


def test_material_colors_same_text_same_color():
    """12/01: 재질 글자가 완전히 같으면 같은 색, 다르면 다른 색(처음 나온 순서, 10색 반복), 빈 행은 색 없음."""
    from app.a3_judge.history_sheet.service import MATERIAL_COLORS, material_colors

    vals = [["안내"], ["재질"], ["가, 나"], ["가, 나"], [], ["가, 나, 다"], ["가, 나"]]
    got = dict(material_colors(vals, 0))
    assert got[2] == got[3] == got[6] == MATERIAL_COLORS[0]
    assert got[5] == MATERIAL_COLORS[1]
    assert 4 not in got


def test_sync_skips_when_unchanged(tmp_path, monkeypatch):
    """12/01: 값이 그대로면 시트에 다시 쓰지 않는다(처음 한 번은 씀)."""
    from app.a3_judge.history_sheet import service as s

    monkeypatch.setattr(s, "folder_id", lambda: "F")
    monkeypatch.setattr(s, "shipper_folder", lambda root, sid, h: "FA")
    monkeypatch.setattr(s.google_auth, "headers", lambda: {"Authorization": "x"})
    monkeypatch.setattr(s, "_cache_path", lambda: tmp_path / "history_sheets.json")
    monkeypatch.setattr(s, "_find_or_create", lambda sid, folder, h: ("S1", "u"))
    s._remember("A", "FA", "S1", "u")
    monkeypatch.setattr(s.work_db, "list_rows", lambda sid: [_row("a", "BL1")])
    monkeypatch.setattr(s.work_db_more, "list_declarations", lambda sid: [])
    monkeypatch.setattr(s, "alias_values", lambda v: v)
    writes = []
    monkeypatch.setattr(
        s,
        "_call",
        lambda m, u, h, **k: writes.append(m) or {"sheets": [{"properties": {"sheetId": 0}}]},
    )
    assert not s.sync("A").get("unchanged") and "PUT" in writes
    writes.clear()
    assert s.sync("A").get("unchanged") and "PUT" not in writes
