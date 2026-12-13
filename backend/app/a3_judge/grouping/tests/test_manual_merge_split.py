"""신고건 합치기·나누기(12/08 기업 피드백) — 담당자가 고친 묶음이 신고건 목록과 품목사항에 그대로 들어가는지.
가상 화주 A 샘플만 쓴다(외부 API 없음). 합치기·나누기 API는 a1_history/groups(KHS)를 그대로 쓴다."""

from app.a3_judge.item_sheet.tests.test_bulk import _upload_a
from tests.e2e.test_p0_flow import client  # noqa: F401


def _decls(client):  # noqa: F811
    return client.get("/api/judge/declarations", params={"shipper_id": "A"}).json()


def _of(decls, row_id):
    return next(d["declaration_id"] for d in decls if row_id in d["row_ids"])


def test_merge_rows_from_two_declarations_into_one(client):  # noqa: F811
    """다른 신고건 행을 한 건으로 합치면 신고건 목록에 그대로 반영된다."""
    decls = _upload_a(client)
    assert len(decls) >= 2
    a, b = decls[0], decls[1]
    rows = [a["row_ids"][0], b["row_ids"][0]]
    r = client.post(
        "/api/history/groups/move",
        json={"shipper_id": "A", "row_ids": rows, "target": a["declaration_id"]},
    )
    assert r.status_code == 200, r.text
    after = _decls(client)
    assert _of(after, rows[0]) == _of(after, rows[1]) == a["declaration_id"]


def test_manual_merge_allows_other_material_but_not_other_vessel():
    """담당자가 합친 행: 재질·색상(→ 실적번호)이 달라도 품목사항 OK, 모선·제조사가 다르면 계속 막음."""
    from app.a3_judge.item_sheet.validate import check_one_declaration
    from app.core.schema.fields import Field
    from app.core.schema.history import C_MATERIAL, HistoryRow
    from app.core.schema.shipper import ShipperSettings

    def row(rid: str, material: str, cargo: str, manual: str | None) -> HistoryRow:
        r = HistoryRow(row_id=rid, shipper_id="A", group_override=manual)
        r.cells[C_MATERIAL] = Field(ai_value=material)
        r.cells["화물관리번호"] = Field(ai_value=cargo)
        r.cells["제조사"] = Field(ai_value="F (CN1)")
        return r

    s = ShipperSettings(shipper_id="A", display_name="A사", required_docs=["CI", "PL", "BL"])
    same_ship = [
        row("1", "도자기제", "26ABCDEFGHI01", "D1"),
        row("2", "폴리프로필렌", "26ABCDEFGHI02", "D1"),
    ]
    assert not any("재질" in x for x in check_one_declaration(same_ship, s))
    auto = [
        row("1", "도자기제", "26ABCDEFGHI01", None),
        row("2", "폴리프로필렌", "26ABCDEFGHI02", None),
    ]
    assert any("재질" in x for x in check_one_declaration(auto, s))  # 자동 묶음은 예전처럼
    other_ship = [
        row("1", "도자기제", "26ABCDEFGHI01", "D1"),
        row("2", "도자기제", "26ZZZZZZZZZ01", "D1"),
    ]
    assert any("모선" in x for x in check_one_declaration(other_ship, s))


def test_split_rows_into_new_declaration_and_undo(client):  # noqa: F811
    decls = _upload_a(client)
    big = next((d for d in decls if len(d["row_ids"]) >= 2), None)
    if big is None:  # 샘플 묶음이 모두 1행이면 나누기를 볼 수 없다
        return
    one = big["row_ids"][-1]
    r = client.post(
        "/api/history/groups/move", json={"shipper_id": "A", "row_ids": [one], "target": "new"}
    )
    assert r.status_code == 200, r.text
    new_id = r.json()["declaration_id"]
    after = _decls(client)
    assert _of(after, one) == new_id != big["declaration_id"]
    assert (
        one not in next(d for d in after if d["declaration_id"] == big["declaration_id"])["row_ids"]
    )
    assert client.post("/api/judge/item-sheet", json={"row_ids": [one]}).status_code == 200
    # 되돌리기 → 원래 자동 묶음으로
    client.post("/api/history/groups/undo", json={"shipper_id": "A", "row_ids": [one]})
    assert _of(_decls(client), one) == _of(decls, one)


def test_review_excel_picked_rows_from_two_declarations(client):  # noqa: F811
    """여러 신고건에서 고른 행만 엑셀 1장에, 신고건 사이 빈 행 1개(12/08)."""
    from io import BytesIO

    from openpyxl import load_workbook

    decls = _upload_a(client)
    a, b = decls[0], decls[1]
    rows = [a["row_ids"][0], b["row_ids"][0]]
    r = client.get(
        "/api/judge/item-sheet/review",
        params={
            "shipper_id": "A",
            "declaration_ids": f"{a['declaration_id']},{b['declaration_id']}",
            "row_ids": ",".join(rows),
        },
    )
    assert r.status_code == 200, r.text
    ws = load_workbook(BytesIO(r.content)).active
    vals = [[c.value for c in row] for row in ws.iter_rows(min_row=2)]
    blank = [i for i, v in enumerate(vals) if not any(v)]
    filled = [v for v in vals if any(v)]
    assert len(filled) == 2 and len(blank) == 1  # 행 2개, 사이 빈 행 1개
