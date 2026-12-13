import json
import re

from app.a3_judge.item_sheet import alias_mask
from app.a3_judge.item_sheet.build import FORM_HEADERS
from app.a3_judge.snapshot.service import build_snapshot
from app.core.schema.declaration import Declaration, DeclarationKey
from app.core.schema.history import COLUMNS, HistoryRow


def _row(rid: str, bl: str, maker: str = "") -> HistoryRow:
    r = HistoryRow(row_id=rid, shipper_id="A")
    r.set_ai("B/L Number", bl)
    if maker:
        r.set_ai("제조사", maker)
    return r


def _decl(did: str, ids: list[str]) -> Declaration:
    return Declaration(declaration_id=did, shipper_id="A", key=DeclarationKey(), row_ids=ids)


def test_snapshot_has_history_and_item_sheet_in_order(monkeypatch):
    monkeypatch.setattr(alias_mask, "alias_pairs", lambda: [])
    a, b, c = _row("a", "BL1"), _row("b", "BL2"), _row("c", "BL3")
    b.cells["B/L Number"].final_value = "BL2-고침"
    snap = build_snapshot("A", [a, b, c], [_decl("D1", ["a"]), _decl("D2", ["c", "b"])], "t")
    assert snap["shipper"] == "A사" and snap["counts"] == {"rows": 3, "declarations": 2}
    assert snap["history"]["columns"] == [
        *COLUMNS,
        "구분(같은 신고건 안 차이)",
    ]  # B/L 맨 앞, 구분 열은 맨 끝(12/04)
    hist = snap["history"]["rows"]
    assert (hist[0][0], hist[0][-1]) == ("BL1", "") and hist[1] == []  # 신고건 사이 빈 행
    assert (hist[2][0], hist[2][-1]) == ("BL3", "B/L Number: BL3") and (
        hist[3][0],
        hist[3][-1],
    ) == ("BL2-고침", "B/L Number: BL2-고침")  # 신고건 순서, 확정 값 우선
    items = snap["item_sheet"]
    assert items["columns"] == list(FORM_HEADERS)
    assert [d["no"] for d in items["declarations"]] == [1, 2]
    assert len(items["declarations"][1]["rows"]) == 2
    json.dumps(snap, ensure_ascii=False)  # 그대로 JSON 칸에 넣을 수 있어야 함


def test_snapshot_masks_shipper_name(monkeypatch):
    monkeypatch.setattr(
        alias_mask, "alias_pairs", lambda: [(re.compile("가상화주", re.IGNORECASE), "A사")]
    )
    snap = build_snapshot("A", [_row("a", "BL1", "가상화주 공장")], [_decl("D1", ["a"])], "t")
    assert "가상화주" not in json.dumps(snap, ensure_ascii=False)


def test_snapshot_new_shipper_uses_display_alias(monkeypatch):
    from app.a3_judge.model_docs import service as md
    from app.a3_judge.snapshot.service import build_snapshot

    monkeypatch.setattr(md, "shipper_alias", lambda _s: "C")
    snap = build_snapshot("S0003", [], [], "2026-12-03 09:00")
    assert snap["shipper"] == "C사" and snap["shipper_id"] == "S0003"
