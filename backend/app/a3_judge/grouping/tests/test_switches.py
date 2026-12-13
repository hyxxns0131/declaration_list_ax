"""기업 설정 스위치가 신고건 결과를 바꾸는지(로직 점검 반영 11/25): sort_by, group_by_color + color_basis,
group_by_vessel·group_by_maker(12/07부터 끌 수 있음, 12/09 연결). 가상 행만 쓴다."""

from app.a3_judge.grouping.split import W_NO_CARGO, W_NO_FACTORY, group_rows
from app.a3_judge.item_sheet.validate import check_one_declaration
from app.a4_settings.engine.service import merge_rules
from app.a4_settings.shippers.service import validate
from app.core.schema.history import (
    C_BL,
    C_CARGO,
    C_MAKER,
    C_MATERIAL,
    COLOR_COLUMN,
    OUTER_COLOR_COLUMN,
    HistoryRow,
)


def _row(
    rid: str,
    model: str,
    inner: str = "",
    outer: str = "",
    maker: str = "가상공장 (CN900000001)",
    cargo: str = "26VTEST9000100",
) -> HistoryRow:
    r = HistoryRow(row_id=rid, shipper_id="T", model=model)
    r.set_ai(C_BL, "BLTEST900")
    if cargo:
        r.set_ai(C_CARGO, cargo)
    r.set_ai(C_MAKER, maker)
    r.set_ai(C_MATERIAL, "폴리프로필렌")
    if inner:
        r.set_ai(COLOR_COLUMN, inner)
    if outer:
        r.set_ai(OUTER_COLOR_COLUMN, outer)
    return r


def _settings(**kw: object):
    return merge_rules({"required_docs": ["CI"]}, kw, "T")


def test_sort_by_changes_row_and_declaration_order():
    rows = [_row("r1", "ZZ-9"), _row("r2", "AA-1"), _row("r3", "MM-5")]
    plain = group_rows(rows, _settings())
    by_model = group_rows(rows, _settings(sort_by=["model"]))
    assert plain[0].row_ids == ["r1", "r2", "r3"]  # 비우면 서류 순서
    assert by_model[0].row_ids == ["r2", "r3", "r1"]  # 모델 순
    # 최대 행 수로 끊으면 신고건 구성도 바뀐다
    cut_plain = group_rows(rows, _settings(max_rows_per_declaration=2))
    cut_sorted = group_rows(rows, _settings(max_rows_per_declaration=2, sort_by=["model"]))
    assert cut_plain[0].row_ids != cut_sorted[0].row_ids


def test_color_basis_changes_grouping():
    rows = [
        _row("r1", "A1", inner="흰색", outer="빨강"),
        _row("r2", "A2", inner="흰색", outer="파랑"),
    ]
    off = group_rows(rows, _settings(group_by_color=False))
    inner = group_rows(rows, _settings(group_by_color=True, color_basis="내색"))
    outer = group_rows(rows, _settings(group_by_color=True, color_basis="외색"))
    both = group_rows(rows, _settings(group_by_color=True, color_basis=None))
    assert len(off) == 1 and len(inner) == 1  # 내색이 같으면 한 신고
    assert len(outer) == 2 and len(both) == 2  # 외색(또는 전체)이 다르면 나뉨


def test_group_by_maker_can_be_saved_off():
    """12/07(HS 요청): 제조사 조건은 끌 수 있다. 끈 값은 설정에 그대로 남고 저장 검증도 통과한다."""
    s = merge_rules({}, {"group_by_maker": False}, "T")
    assert s.group_by_maker is False
    validate({"group_by_maker": False, "group_by_vessel": False})


def _vessel_maker_rows() -> list[HistoryRow]:
    """모선 2척(화물관리번호 앞 11자리가 다름) × 제조업소 2곳, 재질은 모두 같음."""
    return [
        _row("v1m1", "A1"),
        _row("v1m2", "A2", maker="다른공장 (CN900000002)"),
        _row("v2m1", "A3", cargo="26VTEST8000100"),
        _row("v2m2", "A4", cargo="26VTEST8000100", maker="다른공장 (CN900000002)"),
    ]


def _groups(rows: list[HistoryRow], **kw: object) -> list[set[str]]:
    return [set(d.row_ids) for d in group_rows(rows, _settings(**kw))]


def test_vessel_and_maker_switch_combinations():
    """12/09 연결: 켠 조건만 신고건을 나눈다(재질 등 다른 조건은 그대로)."""
    rows = _vessel_maker_rows()
    both = _groups(rows, group_by_vessel=True, group_by_maker=True)
    assert sorted(map(sorted, both)) == [["v1m1"], ["v1m2"], ["v2m1"], ["v2m2"]]
    vessel_only = _groups(rows, group_by_vessel=True, group_by_maker=False)
    assert sorted(map(sorted, vessel_only)) == [["v1m1", "v1m2"], ["v2m1", "v2m2"]]
    maker_only = _groups(rows, group_by_vessel=False, group_by_maker=True)
    assert sorted(map(sorted, maker_only)) == [["v1m1", "v2m1"], ["v1m2", "v2m2"]]
    neither = _groups(rows, group_by_vessel=False, group_by_maker=False)
    assert neither == [{"v1m1", "v1m2", "v2m1", "v2m2"}]
    # 기본값(키를 안 정하면) = 둘 다 켬, 지금까지와 같음
    assert _groups(rows) == both


def test_switch_off_keeps_material_split_and_max_rows():
    """모선·제조사를 꺼도 재질 조건·최대 행 수는 그대로 적용된다."""
    rows = _vessel_maker_rows()
    rows[3].set_ai(C_MATERIAL, "유리제")
    off = _groups(rows, group_by_vessel=False, group_by_maker=False)
    assert sorted(map(sorted, off)) == [["v1m1", "v1m2", "v2m1"], ["v2m2"]]
    cut = _groups(rows, group_by_vessel=False, group_by_maker=False, max_rows_per_declaration=2)
    assert sorted(len(g) for g in cut) == [1, 1, 2]  # 폴리프로필렌 3행이 2+1로 끊김


def test_vessel_maker_warnings_only_when_switch_on():
    """화물관리번호·제조사가 빈 행: 켜져 있으면 경고, 끄면 그 조건 경고는 붙이지 않는다(일부러 빈 키)."""
    rows = [_row("r1", "A1", maker="", cargo="")]
    on = group_rows(rows, _settings())[0].warnings
    off = group_rows(rows, _settings(group_by_vessel=False, group_by_maker=False))[0].warnings
    assert W_NO_CARGO in on and W_NO_FACTORY in on
    assert W_NO_CARGO not in off and W_NO_FACTORY not in off


def test_item_sheet_one_declaration_check_follows_switches():
    """품목사항 '한 신고건' 검사(validate)도 같은 키를 써서 스위치를 따른다."""
    rows = _vessel_maker_rows()
    on = check_one_declaration(rows, _settings())
    off = check_one_declaration(rows, _settings(group_by_vessel=False, group_by_maker=False))
    assert on and off == []  # 켜면 모선·제조업소가 다르다는 이유, 끄면 한 신고건


def _repo_shipper(sid: str, **kw: object):
    """저장소 규칙 파일(default.json + rules/shippers/<id>.json)로 만든 A사·B사 설정(화면 저장 값은 읽지 않음)."""
    import json

    from app.a4_settings.engine.service import RULES_DIR

    default = json.loads((RULES_DIR / "default.json").read_text(encoding="utf-8"))
    own = json.loads((RULES_DIR / "shippers" / f"{sid}.json").read_text(encoding="utf-8"))
    return merge_rules(default, {**own, **kw}, sid)


def test_a_and_b_settings_follow_switches():
    """A사·B사 규칙 파일 값 그대로에 스위치만 바꿔도 같은 결과(기본 켬 = 지금까지와 같은 묶음)."""
    rows = _vessel_maker_rows()
    for sid in ("A", "B"):
        base = _repo_shipper(sid)
        assert base.group_by_vessel is True and base.group_by_maker is True
        on = [set(d.row_ids) for d in group_rows(rows, base)]
        assert len(on) == 4  # 모선·제조업소가 모두 다르면 4건(기존 동작)
        off = group_rows(rows, _repo_shipper(sid, group_by_vessel=False, group_by_maker=False))
        assert [set(d.row_ids) for d in off] == [{"v1m1", "v1m2", "v2m1", "v2m2"}]
