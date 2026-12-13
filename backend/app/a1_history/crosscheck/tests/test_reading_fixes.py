"""서류 대조 '다름' 중 우리 판독·형식 문제였던 것 (11/30 실제 서류 점검). 가상 값만."""

from app.a0_reader.extract.grid_parse import _parse_head
from app.a1_history.crosscheck.service import CI_TOTAL_ITEM, _different, item, merge_ai
from app.a1_history.rows.build import is_charge_line, item_lines
from app.core.schema.document import DocumentLine


def test_same_date_in_other_format_is_not_different():
    assert _different(["2026-11-06", "11/6/2026"]) is False
    assert _different(["2026.11.6", "2026-11-06"]) is False
    assert _different(["11/5/2026", "2026-11-06"]) is True  # 날짜가 실제로 다름


def test_packages_prefer_cartons_over_pallets():
    head = _parse_head([["Number  of  Packages", 14, "PALLETS. (999 CARTONS.)"]])
    assert head["total_cartons"] == "999"
    assert _parse_head([["No. of packages", 12]])["total_cartons"] == "12"


def test_charge_lines_are_not_items():
    lines = [
        DocumentLine(model="VB-1", quantity=10, amount=5),
        DocumentLine(model="PALLETS", amount=3),
    ]
    assert is_charge_line(lines[1]) and [ln.model for ln in item_lines(lines)] == ["VB-1"]


def test_ci_total_follows_code_not_ai():
    it = item(CI_TOTAL_ITEM, 100.0, None, None, 105.0)
    it["code_different"] = it["different"] = False  # 코드: 본품 줄 합과 같음
    it["status"] = "일치"
    merge_ai([it], {CI_TOTAL_ITEM: {"same": False, "what": "합계 다름"}})
    assert it["different"] is False and it["ai"]["what"] == "합계 다름"


def test_second_invoice_becomes_reference():
    """PL과 인보이스 번호가 같은 것만 CI, 다른 인보이스는 참고(CI_REF) — B사 국내 원화 인보이스(HS 11/30)."""
    from app.a0_reader.extract.service import _combined_name, mark_reference_invoices
    from app.core.schema.document import ParsedDocument

    def d(i, t, inv):
        return ParsedDocument(doc_id=i, shipper_id="B", folder_id="f", doc_type=t, invoice_no=inv)

    docs = [d("1", "CI", "VK-IN-0001"), d("2", "CI", "EXP1217/2026"), d("3", "PL", "EXP 1217/2026")]
    changed = mark_reference_invoices(docs)
    assert [x.doc_id for x in changed] == ["1"] and docs[0].doc_type == "CI_REF"
    assert docs[1].doc_type == "CI"
    # 번호로 가를 수 없으면 바꾸지 않는다
    assert mark_reference_invoices([d("1", "CI", "A"), d("2", "CI", "B"), d("3", "PL", "C")]) == []
    assert _combined_name("VBL001_PL&INV.xlsx") and not _combined_name(
        "VBL001 10.30 - AIR FRYER.xls"
    )


def test_value_in_one_doc_only_is_not_mismatch_even_if_ai_says_so():
    """B/L 번호가 BL에만, 순중량이 PL에만 있으면 누락이지 불일치가 아니다(HS 12/08)."""
    bl = item("B/L 번호", None, None, "BL0001", "BL0001", cell="B/L Number")
    net = item("순중량", None, 95.5, None, None, cell="순중량")
    two = item("모델", "M-1", "M-2", None, "M-1", cell="모델")
    for it in (bl, net, two):
        assert it["status"] in ("일치", "불일치")
    merge_ai([bl, net], {"B/L 번호": {"same": False}, "순중량": {"same": False}})
    assert bl["different"] is False and bl["status"] == "일치"
    assert net["different"] is False
    merge_ai([two], {"모델": {"same": False}})
    assert two["different"] is True  # 서류 2개가 실제로 다르면 그대로 불일치


def test_same_values_with_one_empty_doc_is_not_mismatch():
    it = item("모델", "Z-1", "Z-1", "", None, cell="모델")
    merge_ai([it], {"모델": {"same": False, "reason": "BL에 모델명 없음"}})
    assert it["different"] is False
