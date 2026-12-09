from datetime import date

from app.a3_judge.record_pick.rank import choose_record
from app.core.schema.record import Record


def _rec(no: str, mats: list[str], spec: str, day: str) -> Record:
    return Record(
        record_no=no,
        factory_code="F1",
        materials=mats,
        spec_class=spec,
        approved_on=day,
        product_names=["볼"],
    )


def test_note_only_when_chosen_record_has_no_spec():
    recs = [
        _rec("R1", ["고무제", "유리제"], "깊이 2.5cm 이상", "2023-12-12"),
        _rec("R2", ["유리제"], "", "2024-01-01"),  # 덜 포괄적, 구분 비어 있음
    ]
    out = choose_record(recs, ["유리제"], "F1", "", "볼", date(2026, 12, 9), spec="깊이 2.5cm 이상")
    assert out.record_no == "R1"
    assert "재질 구분 기록 없음" not in out.note


def test_note_when_chosen_record_has_no_spec():
    recs = [_rec("R2", ["유리제"], "", "2024-01-01")]
    out = choose_record(recs, ["유리제"], "F1", "", "볼", date(2026, 12, 9), spec="깊이 2.5cm 이상")
    assert out.record_no == "R2"
    assert "재질 구분 기록 없음" in out.note and out.need_check
