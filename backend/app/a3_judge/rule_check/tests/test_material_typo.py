from app.a3_judge.rule_check.material_rule import check_material, typo_guess

KNOWN = frozenset({"무착색유리제(가열조리용)", "무착색유리제", "스테인레스", "고무제"})


def test_typo_one_letter_missing():
    assert typo_guess("무착색유리제(가열조용)", KNOWN) == "무착색유리제(가열조리용)"
    out = check_material("무착색유리제(가열조용), 스테인레스", KNOWN)
    assert any("오타일 수 있음" in m and "가열조리용" in m for m in out)


def test_no_guess_when_far():
    assert typo_guess("알루미늄", KNOWN) is None
