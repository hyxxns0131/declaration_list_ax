from app.a3_judge.material.codes import normalize
from app.a3_judge.rule_check.material_rule import check_material, typo_guess

KNOWN = frozenset(
    {"무착색유리제(가열조리용)", "착색유리제(가열조리용)", "무착색유리제", "스테인레스", "고무제"}
)


def test_typo_one_letter_missing_with_close_sibling():
    assert typo_guess("무착색유리제(가열조용)", KNOWN) == "무착색유리제(가열조리용)"
    out = check_material("무착색유리제(가열조용), 스테인레스", KNOWN)
    assert any("오타일 수 있음" in m and "가열조리용" in m for m in out)


def test_normalize_fixes_typo_but_keeps_check():
    value, uncertain = normalize("무착색유리제(가열조용), 고무제", {}, set(KNOWN))
    assert value == "고무제, 무착색유리제(가열조리용)"
    assert not uncertain  # 오타 맞춤은 확인 필요 아님(비고 끝에 적음, 12/09)


def test_no_guess_when_far():
    assert typo_guess("알루미늄", KNOWN) is None


from app.a3_judge.material.equiv import typo_of  # noqa: E402

MORE = frozenset(
    {
        "무착색유리제(가열조리용)",
        "착색유리제(가열조리용)",
        "유리제(가열조리용이외)",
        "유리제(가열조리용)",
        "강화유리제",
        "합성수지제(PP)",
        "합성수지제(PE)",
        "금속제(불소수지도장)",
    }
)


def test_safe_cases_fixed():
    assert typo_of("무착색유리제(가열조용)", MORE) == "무착색유리제(가열조리용)"
    assert typo_of("금속제(불소수지도)", MORE) == ""  # 끝 글자 빠짐 → 고치지 않음
    assert typo_of("금속제(불소지도장)", MORE) == "금속제(불소수지도장)"  # 가운데 1글자


def test_risky_cases_not_fixed():
    assert typo_of("착색유리제(가열조용)", MORE) == ""  # 무착색/착색 둘 다 가능
    assert typo_of("유리제(가열조리용이)", MORE) == ""  # '이외' 끝 → 뜻 바뀜
    assert typo_of("화유리제", MORE) == ""  # 맨 앞 글자
    assert typo_of("합성수지제(PF)", MORE) == ""  # 영문 바뀜


def test_meaning_changing_edits_not_fixed():
    assert typo_of("강유리제", MORE | {"유리제"}) == ""  # 유리제+강 일 수도
    assert typo_of("무색유리제(가열조리용)", MORE) == ""  # 착색→무색 일 수도
    assert typo_of("유리제(가열조리용외)", MORE) == ""  # 가열조리용+외 일 수도


def test_source_review_uses_typo_fix():
    from datetime import date

    from app.a3_judge.material.source_review import review

    known = MORE | {"스테인레스", "고무제"}
    out = review(
        date(2026, 12, 9),
        "M1",
        "",
        ("R1", ["고무제", "금속제(불수지도장)", "무착색유리제(가열조용)", "스테인레스"]),
        ["스테인레스", "불소수지", "고무제", "무착색유리제(가열조리용)"],
        ["고무제", "금속제(불소수지도장)", "무착색유리제(가열조리용)", "스테인레스"],
        {},
        known,
    )
    assert not out["warnings"], out["warnings"]
