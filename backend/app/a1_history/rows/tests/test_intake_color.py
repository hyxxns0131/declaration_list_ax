"""입고리스트 색상 → 검역이력 색상 칸 (B기업, SAMC 피드백 11/30). 가상 자료만."""

from app.a1_history.rows.build import build_rows, intake_line
from app.core.schema.document import DocumentLine, ParsedDocument
from app.core.schema.history import COLOR_COLUMN, OUTER_COLOR_COLUMN
from app.core.schema.shipper import ShipperSettings


def _doc(t: str, lines: list[DocumentLine]) -> ParsedDocument:
    return ParsedDocument(doc_id=t.lower(), shipper_id="B", folder_id="f", doc_type=t, lines=lines)


SET = ShipperSettings(shipper_id="B", display_name="B사", required_docs=["CI", "PL", "BL"])


def test_color_comes_from_intake_list_when_ci_pl_have_none():
    ci = _doc("CI", [DocumentLine(model="VB-100", cartons=2, amount=10)])
    pl = _doc("PL", [DocumentLine(model="VB-100", cartons=2)])
    intake = _doc(
        "INTAKE_LIST", [DocumentLine(model="vb-100", color="내색 연분홍", outer_color="흰색")]
    )
    row = build_rows("B", [ci, pl, intake], SET, None)[0]
    assert row.val(COLOR_COLUMN) == "내색 연분홍" and row.val(OUTER_COLOR_COLUMN) == "흰색"
    assert row.cells[COLOR_COLUMN].evidence[0].source == "INTAKE_LIST"


def test_intake_without_model_matches_by_quantity_and_amount():
    intake = _doc(
        "INTAKE_LIST",
        [
            DocumentLine(quantity=248, amount=100.5, color="MERINGUE"),
            DocumentLine(quantity=168, amount=80.0, color="SHELL PINK"),
        ],
    )
    hit = intake_line(intake, DocumentLine(model="M1", quantity=168, amount=80.0))
    assert hit is not None and hit.color == "SHELL PINK"
    # 인보이스가 USD·입고리스트가 원화여도 수량이 하나로 맞으면 같은 품목
    usd = intake_line(intake, DocumentLine(model="M1", quantity=248, amount=1.5))
    assert usd is not None and usd.color == "MERINGUE"
    # 수량이 같은 줄이 여럿이고 금액으로도 못 가르면 고르지 않는다
    twin = _doc(
        "INTAKE_LIST",
        [
            DocumentLine(quantity=10, amount=1, color="A"),
            DocumentLine(quantity=10, amount=2, color="B"),
        ],
    )
    assert intake_line(twin, DocumentLine(model="M3", quantity=10, amount=9)) is None


def test_document_color_wins_and_ambiguous_intake_is_not_guessed():
    ci = _doc("CI", [DocumentLine(model="VB-100", color="파랑", cartons=1)])
    intake = _doc("INTAKE_LIST", [DocumentLine(model="VB-100", color="빨강")])
    row = build_rows("B", [ci, intake], SET, None)[0]
    assert row.val(COLOR_COLUMN) == "파랑"  # CI 값 우선
    two = _doc(
        "INTAKE_LIST",
        [DocumentLine(model="VB-200", color="빨강"), DocumentLine(model="VB-200", color="초록")],
    )
    assert intake_line(two, DocumentLine(model="VB-200")) is None  # 색이 여럿이면 고르지 않음
