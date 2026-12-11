"""같은 B/L·같은 모델 CI 줄은 한 행(12/12 SAMC: 900개 + 무상 1개 → 901)."""

from app.a1_history.rows.build import merge_same_model
from app.core.schema.document import DocumentLine


def test_same_model_lines_summed():
    a = DocumentLine(
        model="CAF-1", quantity=900, cartons=900, net_kg=3870, amount=235485, qty_per_carton=1
    )
    b = DocumentLine(model="CAF-1", quantity=1, cartons=1, net_kg=4.3, amount=0, qty_per_carton=1)
    c = DocumentLine(model="CAF-2", quantity=5, cartons=5, net_kg=1, amount=10)
    out, first = merge_same_model([a, b, c])
    assert [ln.model for ln in out] == ["CAF-1", "CAF-2"] and first == [0, 2]
    m = out[0]
    assert (m.quantity, m.cartons, m.amount, m.qty_per_carton) == (901, 901, 235485, 1)
    assert round(m.net_kg or 0, 2) == 3874.3


def test_not_merged_when_color_part_or_no_model_differs():
    lines = [
        DocumentLine(model="X", color="RED", quantity=1),
        DocumentLine(model="X", color="BLUE", quantity=1),
        DocumentLine(model="X", is_part=True, quantity=1),
        DocumentLine(model="", quantity=1),
        DocumentLine(model="", quantity=1),
    ]
    out, _ = merge_same_model(lines)
    assert len(out) == 5


def test_merge_note_counts():
    from app.a1_history.rows.build import merge_note

    a = DocumentLine(model="CAF-1", quantity=900)
    b = DocumentLine(model="CAF-1", quantity=1)
    qtys: dict = {}
    merge_same_model([a, b], qtys)
    assert merge_note(qtys[0]) == "같은 모델 CI 2줄 합침 (900 + 1)"
