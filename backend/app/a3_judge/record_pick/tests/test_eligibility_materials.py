from app.a3_judge.record_pick.eligibility import covers_materials, material_set
from app.core.schema.record import Record


def _rec(mats):
    return Record.model_construct(materials=mats)


def test_plus_and_count_split():
    assert material_set(["PP(1)+금속제"]) == {"PP", "금속제"}
    assert material_set(["합성수지제(PP, PE)"]) == {"합성수지제(PP, PE)"}


def test_covers_joined_sample():
    assert covers_materials(["금속제", "도자기제"], _rec(["금속제+도자기제"]))


def test_bare_base_not_guessed():
    assert not covers_materials(["금속제(불소수지도장)"], _rec(["금속제"]))
