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
    assert vals[1] == [*COLUMNS, "구분(같은 신고건 안 차이)"]
    assert (vals[2][0], vals[2][-1]) == ("BL1", "")  # 1행짜리 신고건은 차이 없음
    assert vals[3] == []  # 신고건 경계
    assert (vals[4][0], vals[4][-1]) == ("BL2-고침", "")  # 확정 값 우선
    assert vals[5] == [] and (vals[6][0], vals[6][-1]) == ("BL3", "")  # 신고건 밖 행은 맨 뒤


def test_diff_column_model_first():
    """12/04 피드백: 같은 신고건 안에서 갈리는 값(모델명이 다르면 모델)을 맨 앞에."""
    a, b = _row("a", "BL1"), _row("b", "BL1")
    a.model, b.model = "CAF-1", "CAF-2"
    vals = build_values("A", [a, b], [["a", "b"]], "t")
    assert [v[-1] for v in vals[2:]] == ["모델: CAF-1", "모델: CAF-2"]


def test_diff_column_name_when_model_is_item_code():
    """모델이 숫자 품목코드면 영문명·색상 등 사람이 읽는 칸이 먼저(모델 없는 화주)."""
    a, b = _row("a", "BL1"), _row("b", "BL1")
    a.model, b.model = "89850000000001", "89850000000002"
    a.set_ai("영문 제품명", "STONEWARE (WHITE SET)")
    b.set_ai("영문 제품명", "STONEWARE (BLACK POT)")
    vals = build_values("A", [a, b], [["a", "b"]], "t")
    assert vals[2][-1] == "영문 제품명: STONEWARE (WHITE SET)"


def test_diff_column_shows_two_key_cols():
    """12/04 LSY: 갈리는 칸이 여러 개면 핵심 2개까지만(A사·B사 같은 규칙)."""
    a, b = _row("a", "BL1"), _row("b", "BL2")
    a.model, b.model = "CAF-1", "CAF-2"
    a.set_ai("영문 제품명", "POT")
    b.set_ai("영문 제품명", "PAN")
    vals = build_values("A", [a, b], [["a", "b"]], "t")
    assert vals[2][-1] == "모델: CAF-1 · 영문 제품명: POT"


def test_sheet_values_checkbox_first_no_group_col():
    """12/04 LSY: 시트는 맨 앞 체크박스 → 바로 B/L, 구분 열은 시트에 안 씀. 신고건 사이 빈 행엔 체크박스 없음."""
    from app.a3_judge.history_sheet.service import (
        CHECK_HEAD,
        ID_HEAD,
        checkbox_requests,
        sheet_ids,
        sheet_values,
    )

    a, b, c = _row("a", "BL1"), _row("b", "BL2"), _row("c", "BL3")
    order = [["a", "b"], ["c"]]
    ids = sheet_ids([a, b, c], order)
    sv = sheet_values(build_values("A", [a, b, c], order, "t"), ids, {"b"})
    assert sv[0][0] is False
    assert sv[1] == [CHECK_HEAD, *COLUMNS, ID_HEAD]  # 맨 끝 숨긴 행 id 열(12/12 양방향)
    assert sv[2][-1] == "a" and sv[3][-1] == "b"
    assert sv[2][:2] == [False, "BL1"] and sv[3][:2] == [True, "BL2"]  # 체크 남김
    assert sv[4] == [] and sv[5][:2] == [False, "BL3"]
    ranges = [
        (
            r["setDataValidation"]["range"].get("startRowIndex"),
            r["setDataValidation"]["range"].get("endRowIndex"),
        )
        for r in checkbox_requests(0, sv)
        if "rule" in r.get("setDataValidation", {})
    ]
    assert ranges == [(0, 1), (2, 4), (5, 6)]


def test_read_checks():
    from app.a3_judge.history_sheet.service import read_checks

    ids = ["a", "b", "", "c"]
    assert read_checks([True, "체크", False, True, None, "TRUE"], ids) == (True, ["b", "c"])
    assert read_checks([False, "체크", True], ids) == (False, ["a"])
    assert read_checks([], ids) == (False, [])


def test_col_widths_note_fixed_and_notice_skipped():
    from app.a3_judge.item_sheet.fit import NOTE_CHARS, col_widths

    vals = [["아주 긴 안내 문구" * 10], ["B/L", "비고"], ["ABCDEFGHIJ", "⚠️ 길고 긴 경고" * 20]]
    w = col_widths(vals, skip_rows=1, header_row=1)
    assert w == [12, NOTE_CHARS]


def test_b1_time_first():
    from app.a3_judge.history_sheet.service import sheet_values

    sv = sheet_values(build_values("A", [], [], "2026-12-04 15:00"), [])
    assert sv[0][1].startswith("2026-12-04 15:00 반영 · ") and NOTICE in sv[0][1]


def test_sheet_note_one_line():
    from app.a3_judge.history_sheet.service import sheet_ids, sheet_values

    a = _row("a", "BL1")
    a.set_ai("비고", "⚠️ 가: 하나\n⚠️ 나: 둘")
    sv = sheet_values(build_values("A", [a], [["a"]], "t"), sheet_ids([a], [["a"]]))
    assert sv[2][-2] == "⚠️ 가: 하나 ⚠️ 나: 둘"


def test_header_ui_blue_bold():
    from app.a3_judge.item_sheet.fit import sheet_requests

    reqs = sheet_requests(0, [["안내"], ["B/L", "비고"], ["x", "y"]], skip_rows=1, header_row=1)
    head = [
        r for r in reqs if "repeatCell" in r and r["repeatCell"]["range"].get("startRowIndex") == 1
    ]
    fmt = head[0]["repeatCell"]["cell"]["userEnteredFormat"]
    # 화면 연한 하늘(#E7F2FD) 바탕 + 남색 굵은 글자(12/07)
    assert fmt["textFormat"]["bold"]
    assert fmt["backgroundColor"]["blue"] > fmt["backgroundColor"]["red"]
    assert fmt["textFormat"]["foregroundColor"]["red"] < 0.2
