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


def test_parse_factory_code_name_address():
    from app.a2_registry.drive_import.shipping_decl import parse_factories

    got = parse_factories([
        "제조원 SAMPLE CHINAWARE (THAILAND) CO.,LTD",
        "123 MOO 4 SAMPLE ROAD 10000 THAILAND",
        "업소코드 TH 123456789",
    ])
    assert got == [{"code": "TH123456789", "name": "SAMPLE CHINAWARE (THAILAND)",
                    "address": "123 MOO 4 SAMPLE ROAD 10000 THAILAND"}]


def test_factory_code_not_from_cargo_or_item_code():
    from app.a2_registry.drive_import.shipping_decl import parse_factories

    assert parse_factories(["12ABCDE1234567890123", "식탁용식기 (89850000000001)", "A12345678901"]) == []


def test_factory_addresses():
    from app.a2_registry.drive_import.shipping_decl import factory_addresses

    lines = ["제조원 COMPANY B (THAILAND) CO.,LTD", "1 MOO 2 SAMPLE ROAD 10000", "식탁용식기 (89850000000001)"]
    assert factory_addresses(lines) == ["1 MOO 2 SAMPLE ROAD 10000"]
