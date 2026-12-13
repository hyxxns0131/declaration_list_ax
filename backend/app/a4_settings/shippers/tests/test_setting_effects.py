"""화면에서 '연결 전'으로 보이던 설정이 실제 판단에 반영되는지(12/09 신규 화주 검증 — 저장 성공과 처리 반영을 구분).

판단 코드(a3_judge, LSY)의 실제 함수를 그대로 불러 설정만 바꿔 결과를 비교한다(코드는 읽기만).
- record_spec_match: 실적 고를 때 재질 구분이 다른 실적을 뺄지(judge_row._record → choose_record same_spec)
- spec_from_test_limits: 다른 근거가 없을 때 성적서 기준 단위로 재질 구분을 짐작할지(judge_row._spec_from_reports)
record_spec_overrides는 a3_judge/pipeline/tests/test_spec_settings.py(LSY)에서 확인한다.
가상 실적·행만 쓴다. 담당: JUJ
"""

from datetime import date

from app.a3_judge.pipeline.context import JudgeContext
from app.a3_judge.pipeline.judge_row import _record, _spec_from_reports
from app.a4_settings.engine.service import merge_rules
from app.core.schema.history import C_MAKER, C_MATERIAL, C_NAME_KO, C_RECORD, C_SPEC, HistoryRow
from app.core.schema.record import Record, SamplePart

SPEC_ROW = "깊이 2.5cm 이상"


def _records() -> list[Record]:
    """같은 공장·재질·품명, 재질 구분만 다른 실적 2개. 다른 구분(R-OTHER)이 더 최근 승인."""
    common = {
        "factory_code": "CN900000001",
        "factory_name": "가상공장",
        "materials": ["폴리프로필렌"],
        "product_names": ["냄비"],
    }
    return [
        Record(record_no="202300000001", spec_class=SPEC_ROW, approved_on="2023-01-10", **common),
        Record(
            record_no="202400000002",
            spec_class="깊이 2.5cm 미만",
            approved_on="2024-06-01",
            **common,
        ),
    ]


def _row() -> HistoryRow:
    r = HistoryRow(row_id="r1", shipper_id="T", model="PT-1")
    r.set_ai(C_MAKER, "가상공장 (CN900000001)")
    r.set_ai(C_MATERIAL, "폴리프로필렌")
    r.set_ai(C_NAME_KO, "냄비")
    r.set_ai(C_SPEC, SPEC_ROW)
    return r


def _pick(**rules: object) -> str:
    ctx = JudgeContext(
        settings=merge_rules({}, rules, "T"),
        history=[],
        records=_records(),
        products={},
        today=date(2026, 12, 9),
    )
    row = _row()
    _record(row, None, ctx, "")
    return row.text(C_RECORD).split(" ")[0]


def test_record_spec_match_changes_chosen_record():
    assert _pick(record_spec_match="same") == "202300000001"  # 구분이 같은 실적만
    assert _pick(record_spec_match="ignore") == "202400000002"  # 구분을 안 보면 더 최근 실적
    # 기존 규칙 따름: same_record_same_spec 값대로
    assert _pick(record_spec_match="inherit", same_record_same_spec=True) == "202300000001"
    assert _pick(record_spec_match="inherit", same_record_same_spec=False) == "202400000002"


TABLE = {
    "_source": "공전 구분 표(시험)",
    "유리제": [
        {"depth_max_cm": 2.5, "unit": "area", "limits": {"납": 8.0, "카드뮴": 0.7}},
        {"depth_min_cm": 2.5, "heat": True, "unit": "volume", "limits": {"납": 0.5}},
    ],
}


def _guess(**rules: object):
    rec = Record(
        record_no="202300000009",
        materials=["무착색유리제(가열조리용)"],
        sample_parts=[
            SamplePart(material="무착색유리제(가열조리용)", part="접시 [단위 µg/cm2 | 납 8]")
        ],
    )
    ctx = JudgeContext(settings=merge_rules({}, rules, "T"), history=[], records=[rec], products={})
    row = HistoryRow(row_id="g1", shipper_id="T", model="GL-1")
    row.set_ai(C_NAME_KO, "유리 접시")
    row.set_ai(C_RECORD, "202300000009 (2023.01.01)")
    return _spec_from_reports(row, ctx, TABLE)


def test_spec_from_test_limits_on_off():
    on = _guess(spec_from_test_limits=True)
    assert on and "2.5" in on[0] and "미만" in on[0]  # 면적당 단위 → 얕은(2.5cm 미만) 행
    assert _guess(spec_from_test_limits=False) is None  # 끄면 짐작하지 않음
