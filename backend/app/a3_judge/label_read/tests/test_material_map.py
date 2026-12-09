"""라벨 재질 칸 → 재질 코드명(AI 없음). 코드명 목록·약어표는 시험용(실제 Supabase 목록 아님)."""

from app.a3_judge.label_read.material_map import map_label_materials, split_label_materials, tidy

KNOWN = {
    "스테인레스",
    "금속제(불소수지도장)",
    "고무제",
    "폴리프로필렌",
    "도자기제",
    "유리제",
    "무착색유리제(가열조리용)",
}
ALIASES = {"PP": "폴리프로필렌", "실리콘": "고무제"}


def test_split_and_tidy():
    assert split_label_materials("304 스테인리스. 강화유리") == ["304 스테인리스", "강화유리"]
    assert split_label_materials("금속제(스테인레스 스틸), 불소수지, 고무제") == [
        "금속제(스테인레스 스틸)",
        "불소수지",
        "고무제",
    ]
    assert tidy("304 스테인리스") == "스테인리스" and tidy("SUS304 스테인리스") == "스테인리스"


def test_a_company_examples():
    m = map_label_materials("금속제(스테인레스 스틸), 불소수지, 고무제", KNOWN, ALIASES)
    assert m.code_names == ["고무제", "금속제(불소수지도장)", "스테인레스"]
    assert {t.raw: t.how for t in m.terms}["금속제(스테인레스 스틸)"].startswith("세부")
    assert m.unknown == []


def test_ocr_and_alias():
    m = map_label_materials("304 스테인리스. 강화유리", KNOWN, ALIASES)
    assert m.code_names == ["스테인레스"] and m.unknown == ["강화유리"]  # 강화유리는 AI 후보로
    assert map_label_materials("PP, 실리콘", KNOWN, ALIASES).code_names == [
        "고무제",
        "폴리프로필렌",
    ]


def test_exact_code_name_and_unknown():
    assert map_label_materials("도자기제", KNOWN).code_names == ["도자기제"]
    m = map_label_materials("무착색유리제(오븐용)", KNOWN)
    assert m.code_names == [] and m.unknown == [
        "무착색유리제(오븐용)"
    ]  # 코드명 목록에 없는 표기 → 확인·AI 후보


def test_ocr_missing_comma_splits_words():
    """12/01 시험: 라벨 '고무제, 불소수지'를 OCR이 '고무제 불소수지'로 읽음 → 낱말마다 맞춘다."""
    from app.a3_judge.label_read.material_map import map_label_materials

    known = {"고무제", "금속제(불소수지도장)", "폴리프로필렌", "스테인레스"}
    m = map_label_materials("고무제 불소수지, 폴리프로필렌", known)
    assert [t.raw for t in m.terms] == ["고무제", "불소수지", "폴리프로필렌"]
    assert m.terms[0].code_name == "고무제"
    # 재질처럼 안 보이는 말은 나누지 않는다
    assert [t.raw for t in map_label_materials("신소재 엑스", known).terms] == ["신소재 엑스"]


def test_detail_tried_even_when_whole_has_many_candidates():
    """12/01 실제 라벨: 통째로는 후보가 여럿(스테인레스·스테인레스합금제·철합금제)이어도 세부 '스테인레스 스틸'로 맞춘다."""
    from app.a3_judge.label_read.material_map import map_label_materials

    known = {"스테인레스", "스테인레스합금제", "철합금제", "금속제(불소수지도장)"}
    t = map_label_materials("금속제(스테인레스 스틸)", known).terms[0]
    assert t.code_name == "스테인레스", t


def test_bare_base_covered_by_detail_code():
    """12/09: 공식 코드명에 맨 '금속제'는 없다 → '금속제(불소수지도장)'이 같이 있으면 못 맞춤으로 안 보임."""
    from app.a3_judge.label_read.material_map import map_label_materials

    known = {"금속제(불소수지도장)", "불소수지", "고무제"}
    got = map_label_materials("금속제, 불소수지 코팅", known, {})
    assert got.code_names == ["금속제(불소수지도장)"]
    assert got.unknown == []
    assert got.terms[0].covered and "세부 재질에 포함" in got.terms[0].how


def test_bare_base_alone_stays_unknown():
    from app.a3_judge.label_read.material_map import map_label_materials

    got = map_label_materials("금속제, 고무제", {"금속제(불소수지도장)", "고무제"}, {})
    assert got.unknown == ["금속제"]


def test_ocr_last_char_typo():
    """12/09 B사 라벨: '도자기4' → 도자기제(OCR 오타 추정, 확인 필요)."""
    from app.a3_judge.label_read.material_map import map_label_materials

    m = map_label_materials("도자기4", {"도자기제", "유리제"}, {})
    assert m.code_names == ["도자기제"] and "OCR 오타" in m.terms[0].how
    assert map_label_materials("토기4", {"도자기제", "유리제"}, {}).code_names == []
