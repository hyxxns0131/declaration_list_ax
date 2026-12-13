"""검역이력 최종 확인 표: 고친 칸 검사(HS 지시 12/09) — 오류 > 참고 > 문제 없음."""

from app.a1_history.rows.edit_check import (
    bl_shape,
    check_rows,
    date_order_error,
    format_error,
    note_reason,
)
from app.core.schema.fields import Evidence, Field
from app.core.schema.history import C_ARRIVAL, C_BL, C_CARTONS, C_QTY, C_VESSEL, HistoryRow


def _row(rid: str, **cells: Field) -> HistoryRow:
    named = {k.replace("_", " "): v for k, v in cells.items()}
    return HistoryRow(row_id=rid, shipper_id="A", cells=named)


def test_format():
    shapes = {bl_shape("FGLGZ2611006")}
    assert format_error(C_BL, "FGLGZ261101", bl_shapes=shapes) == "같은 화주의 기존 B/L 형식과 다름"
    assert format_error(C_BL, "FGLGZ2611020", bl_shapes=shapes) == ""
    assert format_error("반입지 코드", "0201201") == "8자리가 아님"
    assert format_error("반입지 코드", "02012014") == ""
    assert format_error("도착항 코드", "KRINC") == ""
    assert format_error("선적항 코드", "THBK") == "5자리가 아님"
    assert format_error(C_QTY, "12a") == "숫자가 아님"
    assert format_error(C_CARTONS, "0") == "0 이하"
    assert format_error(C_QTY, "1,200") == ""


def test_date_order():
    ok = _row("r", 선적일=Field(ai_value="2026-11-05"), 입항일=Field(ai_value="2026-11-15"))
    assert date_order_error(ok) == ""
    bad = _row(
        "r",
        선적일=Field(ai_value="2026-11-05"),
        입항일=Field(final_value="2026-11-20"),
        반입일=Field(ai_value="2026-11-15"),
    )
    assert "입항일" in date_order_error(bad)


def test_note_shows_originals():
    cell = Field(ai_value=10, final_value=12)
    assert note_reason(cell, [("CI", 10), ("PL", 10)]) == "원본과 다름 — CI 10 / PL 10"
    assert note_reason(Field(final_value=10), [("CI", 10), ("PL", 11)]) == ""  # 원본 중 하나를 고름
    assert note_reason(Field(final_value="X"), []) == ""  # 원본 없음 = 문제 없음


def test_check_rows_priority_and_group_checks():
    ev = [Evidence(source="PL", ref="d", note="")]
    rows = [
        # B/L을 서류에 없는 번호로 → 오류
        _row("r1", **{"B/L Number": Field(ai_value="FGLGZ2611006", final_value="FGLGZ2611099")}),
        # 카톤 수를 고쳤더니 B/L 합계가 PL과 다름 → 같은 B/L 카톤 칸 모두 오류
        _row(
            "r2",
            **{
                "B/L Number": Field(ai_value="FGLGZ2611020"),
                C_CARTONS: Field(ai_value=5, final_value=6, evidence=ev),
                C_VESSEL: Field(ai_value="SHIP A"),
            },
        ),
        _row(
            "r3",
            **{
                "B/L Number": Field(ai_value="FGLGZ2611020"),
                C_CARTONS: Field(ai_value=5),
                C_VESSEL: Field(ai_value="SHIP A"),
            },
        ),
        _row(
            "r4",
            **{
                "B/L Number": Field(ai_value="FGLGZ2611020"),
                C_CARTONS: Field(ai_value=5),
                C_VESSEL: Field(ai_value="SHIP A", final_value="SHIP B"),
            },
        ),
        # 빈 칸 채우기 → 문제 없음
        _row(
            "r5",
            **{
                "B/L Number": Field(ai_value="FGLGZ2611006"),
                C_ARRIVAL: Field(final_value="2026-11-15"),
            },
        ),
    ]
    out = check_rows(
        rows,
        groups=[["r1", "r5"], ["r2", "r3", "r4"]],
        items={},
        doc_bls={"FGLGZ2611006", "FGLGZ2611020"},
        totals={"FGLGZ2611020": {C_CARTONS: 15.0}},
    )
    assert out["r1"][C_BL] == {"level": "error", "reason": "올라온 서류 어디에도 없는 B/L"}
    assert (
        out["r2"][C_CARTONS]["level"] == "error" and "PL 합계 15" in out["r2"][C_CARTONS]["reason"]
    )
    assert out["r3"][C_CARTONS]["level"] == "error"  # 고치지 않은 같은 B/L 칸도
    assert out["r4"][C_VESSEL]["level"] == "error"  # 모선명이 한 행만 다름
    assert "r2" not in out or C_VESSEL not in out["r2"]
    assert out["r5"][C_ARRIVAL] == {"level": "ok", "reason": ""}


def test_saved_same_as_program_value_is_not_edited():
    """저장만 하고 값이 프로그램 값과 같으면 고친 칸이 아니다(HS 12/11: B/L 칸 '수정' 테두리 오표시)."""
    from app.a1_history.rows.edit_check import changed
    from app.core.schema.fields import Field

    assert not changed(Field(ai_value="SDB87S024117", final_value="SDB87S024117"))
    assert not changed(Field(ai_value=12, final_value="12"))
    assert changed(Field(ai_value="SDB87S024117", final_value="SDB87S024118"))
    assert changed(Field(ai_value=None, final_value="X"))
    assert not changed(Field(ai_value="X"))
