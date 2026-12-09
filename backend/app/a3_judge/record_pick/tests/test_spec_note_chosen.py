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


def _glass_part(tag: str):
    from app.core.schema.record import SamplePart

    return SamplePart(material="무착색유리제(가열조리용)", part=tag, spec="깊이 2.5cm 이상")


def test_report_numbers_beat_sheet_record():
    """성적서 숫자(납 8·카드뮴 0.7 µg/cm²)가 실적DB 규격 구분('이상')보다 먼저, 다름은 note로(12/09)."""
    from app.a3_judge.spec_class.record_spec import sample_spec_info
    from app.a3_judge.spec_class.tests.test_judge_report import TABLE

    r = _rec("R1", ["무착색유리제(가열조리용)"], "", "2023-12-12")
    sp = _glass_part("바스켓 [단위 µg/cm2 | 납 8 → 0 | 카드뮴 0.7 → 불검출]")
    info = sample_spec_info(r, sp, None, "", TABLE)
    assert info.source == "성적서 숫자" and "미만" in info.value
    assert "실적DB 기록" in info.note


def test_depth_text_first_numbers_note():
    from app.a3_judge.spec_class.record_spec import sample_spec_info
    from app.a3_judge.spec_class.tests.test_judge_report import TABLE

    r = _rec("R1", ["무착색유리제(가열조리용)"], "", "2023-12-12")
    sp = _glass_part("볼 *2.5cm이상 [단위 µg/cm2 | 납 8 → 0 | 카드뮴 0.7 → 불검출]")
    info = sample_spec_info(r, sp, None, "", TABLE)
    assert info.source == "깊이 글자" and "이상" in info.value
    assert "성적서 숫자로는" in info.note


def test_old_record_without_numbers_unchanged():
    from app.a3_judge.spec_class.record_spec import sample_spec_info

    r = _rec("R1", ["무착색유리제(가열조리용)"], "", "2023-12-12")
    info = sample_spec_info(r, _glass_part("바스켓"), None, "", None)
    assert info.value == "깊이 2.5cm 이상" and info.source == "실적DB" and not info.note


def test_records_with_spec_uses_report():
    from app.a3_judge.pipeline.judge_row import _records_with_spec
    from app.a3_judge.spec_class.parse import same_spec

    r = _rec("R1", ["무착색유리제(가열조리용)"], "", "2023-12-12")
    r.sample_parts = [_glass_part("바스켓 [단위 µg/cm2 | 납 8 → 0 | 카드뮴 0.7 → 불검출]")]
    from types import SimpleNamespace

    from app.a3_judge.spec_class.tests.test_judge_report import TABLE

    ctx = SimpleNamespace(settings=None, rule=lambda k, d=None: TABLE)
    got = _records_with_spec([r], "깊이 2.5cm 미만, 가열조리용", ctx)[0]  # type: ignore[arg-type]
    assert r.spec_class == ""  # 원본은 그대로
    assert got.spec_class and not same_spec(got.spec_class, "깊이 2.5cm 이상")


def test_depth_text_vs_numbers_accepts_row_side():
    """깊이 글자 '이상' · 숫자 '미만', 행이 '미만'이면 실적을 건너뛰지 않는다(비고만, 12/09)."""
    from types import SimpleNamespace

    from app.a3_judge.pipeline.judge_row import _records_with_spec, _spec_text_number_note
    from app.a3_judge.spec_class.parse import same_spec
    from app.a3_judge.spec_class.tests.test_judge_report import TABLE

    r = _rec("R1", ["무착색유리제(가열조리용)"], "", "2023-12-12")
    r.sample_parts = [_glass_part("볼 *2.5cm이상 [단위 µg/cm2 | 납 8 → 0 | 카드뮴 0.7 → 불검출]")]
    ctx = SimpleNamespace(settings=None, rule=lambda k, d=None: TABLE)
    row_spec = "깊이 2.5cm 미만, 가열조리용"
    got = _records_with_spec([r], row_spec, ctx)[0]  # type: ignore[arg-type]
    assert same_spec(got.spec_class, row_spec)
    note = _spec_text_number_note(r, ctx)  # type: ignore[arg-type]
    assert "깊이 글자" in note and "숫자로는" in note and "확인 필요" not in note
