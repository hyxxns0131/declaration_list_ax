"""12/08 LSY: 칸 경고 2단계 기준 목록 — 필수 14칸(steps.REQUIRED_COLUMNS) 그대로, 재질 구분 조건(4종)."""

from app.a1_history.rows.steps import REQUIRED_COLUMNS
from app.a3_judge.router import required_columns
from app.core.schema.history import C_SPEC


def test_required_columns_from_one_place():
    out = required_columns()
    assert out["required"] == list(REQUIRED_COLUMNS) and len(out["required"]) == 14
    assert out["spec_column"] == C_SPEC and "유리제" in out["spec_families"]
