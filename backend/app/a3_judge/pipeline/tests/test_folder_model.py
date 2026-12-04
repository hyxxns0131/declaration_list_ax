"""A사: 수입신고서 JSON 모델 칸이 드라이브 모델 폴더 이름과 달라도 폴더 이름으로 찾는다(12/04)."""

from app.a3_judge.pipeline import service


def test_folder_name_indexed(monkeypatch):
    p = {"model": "OTHER NAME", "folder_name": "XYZ-A1234BK", "receipt_no": "202400000001"}
    rec = {"model": "R1", "folder_name": "정밀 실적 202400000002"}
    num = {"model": "R2", "folder_name": "202400000003"}
    monkeypatch.setattr(service, "products_for", lambda sid: [p, rec, num])
    monkeypatch.setattr(service, "valid_records", lambda sid, today=None: [])
    monkeypatch.setattr(service, "load_links", lambda sid: {})
    monkeypatch.setattr(service, "item_codes", lambda sid: {})
    ctx = service.build_context("A", [], [])
    assert ctx.products["XYZ-A1234BK"]["receipt_no"] == "202400000001"
    assert "202400000003" not in ctx.products


def test_photo_folder_counts_as_photo():
    from app.a3_judge.pipeline.context import JudgeContext
    from app.a3_judge.pipeline.judge_row import TAG_PHOTO, _photo_check
    from app.a4_settings.engine.service import merge_rules
    from app.core.schema.history import C_NOTE, HistoryRow

    ctx = JudgeContext(settings=merge_rules({}, {"photo_submission_mode": "per_declaration"}, "T"), history=[], products={})
    row = HistoryRow(row_id="r1", shipper_id="T", model="XYZ-1")
    _photo_check(row, ctx)
    assert TAG_PHOTO in str(row.cells[C_NOTE].ai_value)
    ctx.photo_models = {"XYZ-1"}
    _photo_check(row, ctx)
    assert not row.cells[C_NOTE].ai_value
