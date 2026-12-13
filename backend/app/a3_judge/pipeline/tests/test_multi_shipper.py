"""여러 화주 행을 한 표에서 판단할 때(LSY 12/03): 행마다 그 행의 화주 설정·이력으로. 가상 행만."""

from app.a3_judge.item_sheet.tests.test_item_sheet import row
from app.a3_judge.item_sheet.validate import check_one_declaration
from app.a3_judge.pipeline import service
from app.a4_settings.engine.service import merge_rules
from app.core.schema.history import HistoryRow


def test_mixed_rows_use_each_row_shipper(monkeypatch):
    seen: list[tuple[str, list[str], list[str]]] = []

    def fake_ctx(sid, history, targets, today=None, settings=None, extra_docs=None):
        seen.append((sid, [h.row_id for h in history], [t.row_id for t in targets]))
        return sid

    monkeypatch.setattr(service, "build_context", fake_ctx)
    monkeypatch.setattr(
        service,
        "_judge_rows",
        lambda rows, ctx: [r.model_copy(update={"model": ctx}) for r in rows],
    )
    a1, b1, a2 = (
        HistoryRow(row_id=i, shipper_id=s) for i, s in (("a1", "A"), ("b1", "B"), ("a2", "A"))
    )
    out = service.judge_rows("A", [a1, b1, a2], history=[a1, b1, a2])
    assert [r.row_id for r in out] == ["a1", "b1", "a2"]
    assert [r.model for r in out] == ["A", "B", "A"]
    assert ("B", ["b1"], ["b1"]) in seen and ("A", ["a1", "a2"], ["a1", "a2"]) in seen


def test_one_shipper_keeps_dry_run_settings(monkeypatch):
    got = {}
    monkeypatch.setattr(
        service,
        "build_context",
        lambda sid, h, t, today=None, settings=None, extra_docs=None: got.update(
            sid=sid, s=settings
        ),
    )
    monkeypatch.setattr(service, "_judge_rows", lambda rows, ctx: rows)
    s = merge_rules({"required_docs": ["CI"]}, {}, "A")
    service.judge_rows("A", [HistoryRow(row_id="x", shipper_id="A")], history=[], settings=s)
    assert got == {"sid": "A", "s": s}


def test_mixed_shippers_not_one_declaration():
    r1, r2 = row("a"), row("b")
    r2.shipper_id = "U"
    reasons = check_one_declaration([r1, r2], merge_rules({"required_docs": ["CI"]}, {}, "T"))
    assert any("화주가 다른 행" in x for x in reasons)
