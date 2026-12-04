"""규칙 기간(rule_since) — 이전 기간 신고건 보존·다른 기간 행 따로 묶기 (12/03 JUJ 요청). 가상 행만.

HistoryRow.rule_since는 KHS 요청 중이라, 그 칸이 생긴 모양을 테스트 안에서 흉내 낸다(_Row).
"""

from app.a3_judge.grouping import service
from app.a3_judge.grouping.period import in_current_period, row_since
from app.a3_judge.grouping.split import group_rows
from app.a3_judge.grouping.tests.test_grouping import row
from app.a4_settings.engine.service import merge_rules
from app.core.schema.declaration import Declaration, DeclarationKey
from app.core.schema.history import C_MATERIAL, HistoryRow

OLD = "2026-12-01 10:00"
NEW = "2026-12-03 09:00"


class _Row(HistoryRow):
    rule_since: str | None = None


def prow(rid: str, since: str | None, **kw) -> _Row:
    base = row(rid, **kw)
    return _Row(
        **{**base.model_dump(), "rule_since": since}
    )  # HistoryRow.rule_since 생김(KHS 12/04)


def test_no_period_info_behaves_as_before():
    r = row("a")
    assert row_since(r) == "" and in_current_period(r, None)
    assert in_current_period(prow("b", OLD), None)


def test_rows_of_different_periods_not_in_one_declaration():
    s = merge_rules({"required_docs": ["CI"]}, {}, "T")
    decls = group_rows([prow("a", OLD), prow("b", NEW), prow("c", NEW)], s)
    assert sorted(sorted(d.row_ids) for d in decls) == [["a"], ["b", "c"]]


def _fake_db(monkeypatch, rows, saved):
    out: dict = {}
    monkeypatch.setattr(service.work_db, "list_rows", lambda _s: rows)
    monkeypatch.setattr(service.work_db, "save_rows", lambda rs: out.setdefault("rows", rs))
    monkeypatch.setattr(service.work_db_more, "list_declarations", lambda _s: saved)
    monkeypatch.setattr(
        service.work_db_more, "save_declarations", lambda _s, ds: out.setdefault("decls", ds)
    )
    return out


def _decl(did: str, ids: list[str]) -> Declaration:
    return Declaration(declaration_id=did, shipper_id="T", key=DeclarationKey(), row_ids=ids)


def test_regroup_after_change_keeps_old_declarations(monkeypatch):
    # 이전 기간: 최대 행 수 없음 → a·b·c 한 신고건(T-D001), d는 따로(T-D002)
    old = [prow(x, OLD) for x in "abc"] + [prow("d", OLD, mat="유리제")]
    for r, did in zip(old, ["T-D001"] * 3 + ["T-D002"], strict=True):
        r.declaration_id = did
        r.status = "신청 전"
    old[0].cells[C_MATERIAL].final_value = "금속제(담당자)"
    new = [prow(x, NEW) for x in "efg"]
    saved = [_decl("T-D001", ["a", "b", "c"]), _decl("T-D002", ["d"])]
    out = _fake_db(monkeypatch, old + new, saved)
    # 새 규칙: 신고건당 최대 2행
    monkeypatch.setattr(
        service, "get_rules", lambda _s: merge_rules({"max_rows_per_declaration": 2}, {}, "T")
    )

    decls = service.recompute("T", current=NEW)
    ids = {d.declaration_id: d.row_ids for d in decls}
    # 이전 신고건은 번호·행 그대로(새 최대 행 수 2를 적용하지 않음)
    assert ids["T-D001"] == ["a", "b", "c"] and ids["T-D002"] == ["d"]
    # 지금 기간 행만 새 규칙(2행씩), 번호는 이전 번호를 다시 쓰지 않음
    new_groups = sorted(v for k, v in ids.items() if k not in ("T-D001", "T-D002"))
    assert new_groups == [["e", "f"], ["g"]]
    assert all(k > "T-D002" for k in ids if k not in ("T-D001", "T-D002"))
    # 이전 행은 저장 대상이 아님(값·상태·final_value 그대로)
    assert not any(r.row_id in "abcd" for r in out.get("rows", []))
    assert old[0].declaration_id == "T-D001" and old[0].status == "신청 전"
    assert old[0].cells[C_MATERIAL].final_value == "금속제(담당자)"


def test_manual_declaration_number_not_reused(monkeypatch):
    old = [prow("a", OLD)]
    old[0].declaration_id = "T-D001"
    cur = prow("b", NEW)
    cur.group_override = "T-D005"  # 담당자가 정한 신고건
    others = [prow(x, NEW, mat="유리제") for x in "cd"]
    saved = [_decl("T-D001", ["a"]), _decl("T-D005", ["b"])]
    _fake_db(monkeypatch, [*old, cur, *others], saved)
    monkeypatch.setattr(service, "get_rules", lambda _s: merge_rules({}, {}, "T"))

    ids = {d.declaration_id: d.row_ids for d in service.recompute("T", current=NEW)}
    assert ids["T-D001"] == ["a"] and ids["T-D005"] == ["b"]
    assert ids["T-D006"] == ["c", "d"]  # 사람 번호·이전 번호 뒤로


def test_no_row_period_field_means_no_split(monkeypatch):
    """행 칸 rule_since가 아직 없으면 규칙을 바꿔도 기간 구분을 하지 않는다(새 행도 묶이게, 12/04)."""
    from app.a3_judge.grouping import period
    from app.a4_settings.engine import service as engine

    monkeypatch.setattr(engine, "current_rules_since", lambda sid: "2026-12-04T09:00:00+09:00")
    if "rule_since" in period.HistoryRow.model_fields:
        return  # KHS가 칸을 넣으면 이 경우는 없다
    assert period.current_since("A") is None


def test_same_factory_code_or_name_groups_together():
    """제조업소: 코드 대소문자 차이·이름만 있는 행도 같은 공장이면 한 신고건(12/04)."""
    from app.a3_judge.grouping.split import group_rows
    from app.a4_settings.engine.service import merge_rules
    from app.core.schema.history import C_CARGO, C_MAKER, C_MATERIAL

    rows = []
    for i, maker in enumerate(["ACME CO (cnab12)", "ACME CO (CNAB12)", "Acme Co."]):
        r = HistoryRow(row_id=f"r{i}", shipper_id="T", model=f"M{i}")
        r.set_ai(C_CARGO, "26ABCDEFGHI0001")
        r.set_ai(C_MATERIAL, "폴리프로필렌")
        r.set_ai(C_MAKER, maker)
        rows.append(r)
    decls = group_rows(rows, merge_rules({}, {}, "T"))
    assert len(decls) == 1
