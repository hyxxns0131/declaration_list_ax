"""품목사항 검사 = 신고건 규칙 기간의 당시 규칙(rules_at), 못 찾으면 보류 (12/04 JUJ 연결 요청). 가상 행만."""

from app.a3_judge.item_sheet import bulk, period_rules
from app.a3_judge.item_sheet.period_rules import R_MIXED, PeriodRules
from app.a3_judge.item_sheet.tests.test_bulk_rules import row
from app.a4_settings.engine.service import merge_rules
from app.a4_settings.versions.rules_at import MESSAGES, NOT_FOUND, PAST, RulesAt
from app.core.schema.declaration import Declaration, DeclarationKey

OLD = "2026-12-01 10:00"
NEW = "2026-12-04 09:00"
OLD_RULES = merge_rules({"required_docs": ["CI"]}, {}, "T")  # 이전 기간: 최대 행 수 없음
NEW_RULES = merge_rules({"required_docs": ["CI"], "max_rows_per_declaration": 1}, {}, "T")


def _fake_rules_at(monkeypatch, calls: list):
    def fake(shipper_id, since, user_token=None):
        calls.append((since, user_token))
        if since == OLD:
            return RulesAt(status=PAST, rules=OLD_RULES, since=since)
        if since == NEW:
            return RulesAt(status="current", rules=NEW_RULES, since=since)
        return RulesAt(status=NOT_FOUND, since=since, message=MESSAGES[NOT_FOUND])

    monkeypatch.setattr(period_rules, "rules_at", fake)


def _rows(since, *ids):
    return [r.model_copy(update={"rule_since": since}) for r in (row(i) for i in ids)]


def test_past_declaration_checked_with_old_rules(monkeypatch):
    calls: list = []
    _fake_rules_at(monkeypatch, calls)
    pr = PeriodRules("T", user_token="tok")
    # 이전 기간 2행 신고건: 새 규칙(최대 1행)이 아니라 당시 규칙으로 검사 → 통과
    assert bulk.check(pr, _rows(OLD, "a", "b")) == []
    # 지금 기간 2행은 새 규칙(최대 1행)으로 검사 → 걸림
    assert bulk.check(pr, _rows(NEW, "c", "d")) != []
    assert calls == [(OLD, "tok"), (NEW, "tok")]  # 로그인 토큰 전달, 기간마다 한 번만
    bulk.check(pr, _rows(OLD, "e"))
    assert len(calls) == 2


def test_unknown_period_is_held_not_current_rules(monkeypatch):
    _fake_rules_at(monkeypatch, [])
    reasons = bulk.check(PeriodRules("T"), _rows("2026-11-01 00:00", "a"))
    assert reasons == [MESSAGES[NOT_FOUND]]  # 지금 규칙으로 대신 만들지 않음


def test_mixed_periods_held(monkeypatch):
    _fake_rules_at(monkeypatch, [])
    pr = PeriodRules("T")
    assert bulk.check(pr, _rows(OLD, "a") + _rows(NEW, "b")) == [R_MIXED]
    d = Declaration(declaration_id="T-D001", shipper_id="T", key=DeclarationKey(), rule_since=NEW)
    assert bulk.check(pr, _rows(OLD, "a"), d) == [R_MIXED]


def test_zip_excludes_held_declaration_with_reason(monkeypatch, tmp_path):
    _fake_rules_at(monkeypatch, [])
    ok = Declaration(
        declaration_id="T-D001", shipper_id="T", key=DeclarationKey(), row_ids=["a", "b"]
    )
    held = Declaration(declaration_id="T-D002", shipper_id="T", key=DeclarationKey(), row_ids=["c"])
    items = [(1, ok, _rows(OLD, "a", "b")), (2, held, _rows("2026-11-01 00:00", "c"))]
    monkeypatch.setattr(bulk, "_declarations", lambda _s: items)
    monkeypatch.setattr(bulk.work_db_more, "save_item_file", lambda *a, **k: None, raising=False)
    monkeypatch.setattr(bulk.local_db, "audit", lambda *a, **k: None)

    class _S:
        data_path = tmp_path

    monkeypatch.setattr(bulk, "get_settings", lambda: _S())
    out = bulk.export("T", user_token="tok")
    assert [x["declaration_id"] for x in out["included"]] == ["T-D001"]
    assert out["excluded"] == [
        {"declaration_id": "T-D002", "number": 2, "reasons": [MESSAGES[NOT_FOUND]]}
    ]
