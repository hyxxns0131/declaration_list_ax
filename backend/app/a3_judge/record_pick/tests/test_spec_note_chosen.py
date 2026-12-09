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


def test_record_spec_from_samples(monkeypatch):
    from app.a2_registry.records_sheet import service as sheet
    from app.a3_judge.pipeline.judge_row import _records_with_spec
    from app.core.schema.record import SamplePart

    monkeypatch.setattr(
        sheet, "sample_spec", lambda r, sp, s=None: {"BOWL": "깊이 2.5cm 이상"}.get(sp.part, "")
    )
    r = _rec("R1", ["유리제"], "", "2023-12-12")
    r.sample_parts = [SamplePart(material="유리제", part="BOWL")]
    got = _records_with_spec([r], "깊이 2.5cm 이상", None)[0]
    assert got.spec_class == "깊이 2.5cm 이상" and r.spec_class == ""


def test_record_spec_report_numbers_beat_sheet(monkeypatch):
    """성적서 기준 수치(납 8·카드뮴 0.7 µg/cm²)로 정한 구분이 실적DB 규격 구분보다 먼저(12/09)."""
    from app.a2_registry.records_sheet import service as sheet
    from app.a3_judge.pipeline import judge_row
    from app.a3_judge.spec_class.parse import same_spec
    from app.a3_judge.spec_class.tests.test_judge_report import TABLE
    from app.core.schema.record import SamplePart

    monkeypatch.setattr(sheet, "sample_spec", lambda r, sp, s=None: "깊이 2.5cm 이상")
    r = _rec("R1", ["무착색유리제(가열조리용)"], "", "2023-12-12")
    r.sample_parts = [
        SamplePart(
            material="무착색유리제(가열조리용)",
            part="바스켓 [단위 µg/cm2 | 납 8 → 0 | 카드뮴 0.7 → 불검출]",
        )
    ]
    specs = judge_row._record_specs_from_report(r, TABLE)
    assert specs and not same_spec(specs[0], "깊이 2.5cm 이상")
