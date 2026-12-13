"""12/08 LSY: 재질 칸이 신고서·성적서 근거면 라벨 차이는 '참고'로만."""

from datetime import date

from app.a3_judge.material.source_review import review
from app.a3_judge.pipeline.context import JudgeContext
from app.a3_judge.pipeline.judge_row import _material_backed
from app.a4_settings.engine.service import merge_rules
from app.core.schema.fields import Evidence
from app.core.schema.history import C_MATERIAL, HistoryRow


def test_backed_by_decl_or_final():
    row = HistoryRow(row_id="r", shipper_id="T", model="M")
    row.set_ai(C_MATERIAL, "고무제", [Evidence(source="HISTORY", ref="h")])
    assert not _material_backed(row)
    row.set_ai(C_MATERIAL, "고무제", [Evidence(source="IMPORT_DECL", ref="d")])
    assert _material_backed(row)
    assert JudgeContext(settings=merge_rules({}, {}, "T"), history=[], products={})


def test_label_side_only_flag():
    out = review(date(2026, 12, 8), "M", "", ("2026", ["고무제"]), ["폴리프로필렌"], ["고무제"])
    assert out["note"] and out["label_side_only"]
    miss = review(date(2026, 12, 8), "M", "", ("2026", ["고무제", "실리콘"]), [], ["고무제"])
    assert miss["note"] and not miss["label_side_only"]
