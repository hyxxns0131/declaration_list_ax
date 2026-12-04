from app.a2_registry.drive_import.shipping_decl import fix_ocr, parse_lines

# 진단 12/04 모양 그대로(가상 코드·이름)
LINES = [
    "1",
    "세번부호",
    "SAMPLE CHINAWARE (THAILAND)",
    "NEWARE (LMERINGIJE/CAMOMILLE BABY)",
    "식탁용식기 (89 850000000001)",
    "12ABCDE1234567890123",
    "STONEWARE (CAMOMILLE/NIJTMEG BABY)",
    "식탁용오븐웨어 (89850000000002)",
]


def test_parse_code_and_names():
    got = parse_lines(LINES)
    assert set(got) == {"89850000000001", "89850000000002"}
    assert got["89850000000002"] == {
        "name_en": "STONEWARE (CAMOMILLE/NUTMEG BABY)",
        "name_ko": "식탁용오븐웨어",
    }
    assert got["89850000000001"]["name_en"] == "NEWARE (LMERINGUE/CAMOMILLE BABY)"


def test_factory_name_is_not_product():
    got = parse_lines(["SAMPLE CHINAWARE (THAILAND)", "식탁용식기 (89850000000003)"])
    assert got["89850000000003"]["name_en"] == ""


def test_fix_ocr():
    assert fix_ocr("stoneware  (nijtmeg)") == "STONEWARE (NUTMEG)"
