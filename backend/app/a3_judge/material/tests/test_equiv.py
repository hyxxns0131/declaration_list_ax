"""라벨 표기 ↔ 재질 코드명 같은 재질인지. 애매하면 unknown(확인 필요). 가상 값(약어표도 시험용)."""

from app.a3_judge.material.equiv import compare, compare_sets, split_code_name

ALIASES = {"PP": "폴리프로필렌", "실리콘": "실리콘고무"}  # 시험용 약어표
KNOWN = {"금속제(불소수지도장)", "스테인레스", "폴리프로필렌", "유리제", "도자기제", "실리콘고무"}


def test_split_code_name():
    assert split_code_name("금속제(불소수지도장)") == ("금속제", "불소수지도장")
    assert split_code_name("유리제") == ("유리제", "")


def test_coating_label_matches_detail():
    assert compare("불소수지", "금속제(불소수지도장)") == "same"
    assert compare("불소수지 코팅", "금속제(불소수지도장)") == "same"


def test_spelling_and_aliases():
    assert compare("스테인리스", "스테인레스") == "same"
    assert compare("Stainless Steel", "스테인레스") == "same"
    assert compare("PP", "폴리프로필렌", ALIASES) == "same"
    assert compare("유리", "유리제") == "same"


def test_base_only_with_detail_is_unknown():
    """'금속'만 적힌 라벨로는 코팅 여부를 모름."""
    assert compare("금속", "금속제(불소수지도장)") == "unknown"


def test_different_known_material():
    assert compare("PP", "스테인레스", ALIASES, KNOWN) == "different"
    assert compare("도자기제", "유리제", None, KNOWN) == "different"
    assert compare("이상한재질", "유리제", None, KNOWN) == "unknown"


def test_compare_sets():
    got = compare_sets(
        ["불소수지 코팅", "PP", "알수없음"],
        ["금속제(불소수지도장)", "폴리프로필렌"],
        ALIASES,
        KNOWN,
    )
    assert got == {"불소수지 코팅": "same", "PP": "same", "알수없음": "unknown"}


def test_typo_same_only_when_clear():
    """12/08: 신고서·실적의 오타('가열조용', '불수지도장')는 가장 비슷한 공식 코드명이 뚜렷할 때만 같은 재질."""
    from app.a3_judge.material.equiv import compare, typo_of

    known = {
        "무착색유리제(가열조리용)",
        "무착색유리제(가열조리용이외)",
        "금속제(불소수지도장)",
        "스테인레스",
        "고무제",
    }
    assert typo_of("무착색유리제(가열조용)", known) == "무착색유리제(가열조리용)"
    assert compare("무착색유리제(가열조리용)", "무착색유리제(가열조용)", None, known) == "same"
    assert compare("금속제(불수지도장)", "금속제(불소수지도장)", None, known) == "same"
    # 공식 코드명은 오타로 보지 않음
    assert typo_of("무착색유리제(가열조리용이외)", known) == ""
    assert typo_of("폴리프로필렌", known | {"폴리에틸렌"}) == ""


def test_heat_cook_other_is_different():
    """12/08: '…(가열조리용이외)'는 '…(가열조리용)'과 다른 재질(세부 핵심어를 품어도)."""
    from app.a3_judge.material.equiv import compare

    known = {"무착색유리제(가열조리용)", "무착색유리제(가열조리용이외)"}
    assert (
        compare("무착색유리제(가열조리용이외)", "무착색유리제(가열조리용)", None, known)
        == "different"
    )
    assert compare("무착색유리제(가열조리용)", "무착색유리제(가열조리용)", None, known) == "same"


def test_normalize_fixes_clear_typo():
    """12/08: 신고서 재질 오타는 공식 코드명으로 맞춰 후보가 갈리지 않게.
    12/09: 확인 필요로 보지 않고, 맞춘 것은 fixes로 돌려줘 비고 끝에 적는다."""
    from app.a3_judge.material.codes import normalize

    known = {"무착색유리제(가열조리용)", "무착색유리제(가열조리용이외)", "고무제"}
    fixes: dict[str, str] = {}
    assert normalize("고무제, 무착색유리제(가열조용)", {}, known, fixes) == (
        "고무제, 무착색유리제(가열조리용)",
        False,
    )
    assert fixes == {"무착색유리제(가열조용)": "무착색유리제(가열조리용)"}
