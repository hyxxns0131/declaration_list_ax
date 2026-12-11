"""검역이력 시트 ↔ 프로그램 양방향 비교(12/12)."""

from app.a3_judge.history_sheet.two_way import ID_HEAD, base_of, diff, to_value

HEAD = ["체크", "B/L Number", "가격(수출국)", "가격(USD)", ID_HEAD]


def _sheet(*rows):
    return [[False, "안내"], HEAD, *rows]


def _base():
    return base_of(_sheet([False, "BL1", "100", "10", "a"], [], [False, "BL2", "200", "20", "b"]))


def test_sheet_only_edit_is_taken():
    got = [HEAD, [False, "BL1", "150", "10", "a"], [False, "BL2", "200", "20", "b"]]
    now = _base()["rows"]
    d = diff(_base(), got, now)
    assert d["edits"] == [("a", "가격(수출국)", "150")] and not d["conflicts"]


def test_both_changed_is_conflict_and_computed_ignored():
    got = [HEAD, [False, "BL1", "150", "99", "a"], [False, "BL2", "200", "20", "b"]]
    now = dict(_base()["rows"])
    now["a"] = ["BL1", "120", "10"]  # 프로그램도 고침
    d = diff(_base(), got, now)
    assert d["conflicts"] == [("a", "가격(수출국)", "150")] and not d["edits"]  # 가격(USD)는 안 봄


def test_moved_rows_and_added_and_deleted():
    # 줄 순서가 바뀌어도 id로 찾음, 빈 id + 값 = 추가, 없어진 id = 지움(1행은 늘 허용)
    got = [HEAD, [False, "BL3", "5", "", ""], [False, "BL2", "200", "20", "b"]]
    d = diff(_base(), got, _base()["rows"])
    assert d["added"] == [{"B/L Number": "BL3", "가격(수출국)": "5"}]
    assert not d["edits"] and d["deleted"] == ["a"]


def test_too_many_deleted_blocked():
    base = base_of(_sheet(*[[False, f"BL{i}", "1", "1", f"r{i}"] for i in range(10)]))
    got = [HEAD, *[[False, f"BL{i}", "1", "1", f"r{i}"] for i in range(5)]]  # 5개 지움 = 50%
    d = diff(base, got, base["rows"])
    assert d["deleted"] == [] and d["too_many_deleted"] == 5


def test_no_id_column_does_nothing():
    got = [HEAD[:-1], [False, "BL1", "999", "10"]]
    assert diff(_base(), got, _base()["rows"]) == {
        "edits": [],
        "conflicts": [],
        "added": [],
        "deleted": [],
    }


def test_to_value():
    assert to_value("가격(수출국)", "4,668") == 4668
    assert to_value("B/L Number", "001") == "001"


def test_restore_deleted_puts_row_back(tmp_path, monkeypatch):
    """시트에서 지운 행 되돌리기: 프로그램에 다시 넣고 보관 목록에서 뺀다."""
    from app.a3_judge.history_sheet import two_way
    from app.core.schema.history import HistoryRow

    monkeypatch.setattr(two_way, "_deleted_path", lambda: tmp_path / "del.json")
    row = HistoryRow(row_id="r1", shipper_id="A")
    two_way._keep_deleted(row)
    got = []
    import app.a1_history.rows.service as rows

    monkeypatch.setattr(rows, "restore_row", lambda r: got.append(r.row_id) or r)
    assert two_way.restore_deleted("A", "r1") == {"ok": True, "row_id": "r1"}
    assert got == ["r1"]
    assert two_way.deleted_rows("A") == []
