"""수입신고서 찾기: 모델이 안 맞으면 영문 제품명으로(12/04 B사 — 검역이력 모델은 숫자 품목코드, 신고서 모델 칸은 영문 품명)."""

from app.a3_judge.pipeline.context import JudgeContext
from app.a3_judge.pipeline.judge_row import judge_row, product_for
from app.a4_settings.engine.service import merge_rules
from app.core.schema.history import C_MATERIAL, C_NAME_EN, HistoryRow

P_POT = {"model": "STAINLESS POT", "product_en": "STAINLESS POT", "receipt_no": "202400000501",
         "receipt_date": "2024-03-02", "materials": ["스테인레스"], "inspection_type": "정밀"}
P_PAN = {"model": "FRYING PAN COATED", "product_en": "FRYING PAN", "receipt_no": "202400000602",
         "receipt_date": "2024-03-02", "materials": ["금속제(불소수지도장)"], "inspection_type": "정밀"}


def _ctx(products: list[dict]) -> JudgeContext:
    return JudgeContext(
        settings=merge_rules({}, {}, "T"),
        history=[],
        products={p["model"].upper(): p for p in products},
    )


def _row(model: str, name_en: str) -> HistoryRow:
    r = HistoryRow(row_id="r1", shipper_id="T", model=model)
    r.set_ai(C_NAME_EN, name_en)
    return r


def test_same_model_first():
    ctx = _ctx([P_POT])
    ctx.products["12345678901234"] = P_PAN
    assert product_for(_row("12345678901234", "STAINLESS POT"), ctx) is P_PAN


def test_numeric_model_matches_by_english_name():
    ctx = _ctx([P_POT, P_PAN])
    assert product_for(_row("12345678901234", "Stainless-Pot"), ctx) is P_POT
    assert product_for(_row("12345678901234", "FRYING PAN 24CM"), ctx) is P_PAN  # 포함


def test_ambiguous_or_short_name_picks_nothing():
    two = dict(P_POT, model="STAINLESS POT LID", receipt_no="999")
    assert product_for(_row("1", "STAINLESS POT LID AND STAINLESS POT"), _ctx([P_POT, two])) is None
    assert product_for(_row("1", "POT"), _ctx([P_POT])) is None


def test_material_filled_from_matched_decl():
    r = _row("12345678901234", "STAINLESS POT")
    r = judge_row(r, _ctx([P_POT]))
    assert "스테인레스" in r.text(C_MATERIAL)
    assert "자료 추가 필요" not in r.text(C_MATERIAL)
