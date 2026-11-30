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
