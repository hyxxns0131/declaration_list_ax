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

    got = parse_factories(
        [
            "제조원 SAMPLE CHINAWARE (THAILAND) CO.,LTD",
            "123 MOO 4 SAMPLE ROAD 10000 THAILAND",
            "업소코드 TH 123456789",
        ]
    )
    assert got == [
        {
            "code": "TH123456789",
            "name": "SAMPLE CHINAWARE (THAILAND)",
            "address": "123 MOO 4 SAMPLE ROAD 10000 THAILAND",
        }
    ]


def test_factory_code_not_from_cargo_or_item_code():
    from app.a2_registry.drive_import.shipping_decl import parse_factories

    assert (
        parse_factories(["12ABCDE1234567890123", "식탁용식기 (89850000000001)", "A12345678901"])
        == []
    )


def test_factory_addresses():
    from app.a2_registry.drive_import.shipping_decl import factory_addresses

    lines = [
        "제조원 COMPANY B (THAILAND) CO.,LTD",
        "1 MOO 2 SAMPLE ROAD 10000",
        "식탁용식기 (89850000000001)",
    ]
    assert factory_addresses(lines) == ["1 MOO 2 SAMPLE ROAD 10000"]


def test_factory_by_form_labels_with_ocr_errors():
    """양식: '해외제조업소 [축산물:해외작업장…] 등록번호 … 회사명 …' / '주소 …'. OCR 오타(O↔0, I↔1) 보정. 가상 값."""
    from app.a2_registry.drive_import.shipping_decl import parse_factories

    got = parse_factories(
        [
            "해외제조업소",
            "[축산물:해외작업장 등록번호 TH 12345678O 회사명 COMPANY B CO.,LTD",
            "(포장처리·가공장)] 주소 1 MOO 2 SAMPLE ROAD 10000 THAILAND",
            "사업자등록번호 123-45-67890",
        ]
    )
    assert got == [
        {
            "code": "TH123456780",
            "name": "COMPANY B CO.,LTD",
            "address": "1 MOO 2 SAMPLE ROAD 10000 THAILAND",
        }
    ]


def test_fix_factory_code():
    from app.a2_registry.drive_import.shipping_decl import fix_factory_code

    assert fix_factory_code("7H1234S6789") == "??123456789"  # 앞 2자를 못 고치면 뒤 9자리만
    assert fix_factory_code("CN 1234S6789") == "CN123456789"
    assert fix_factory_code("123-45-67890") == ""


def test_factory_code_on_later_line_and_skip_business_no():
    """OCR이 칸 이름과 값을 다른 줄로 읽은 경우. 위쪽 '사업자등록번호'는 건너뜀. 가상 값."""
    from app.a2_registry.drive_import.shipping_decl import parse_factories

    got = parse_factories(
        [
            "A기업",
            "사업자등록번호",
            "123-45-67890",
            "업종",
            "해외제조업소",
            "등록번호",
            "회사명",
            "CN 12345678 9",
            "COMPANY B",
            "주소 1 SAMPLE ROAD",
        ]
    )
    assert [g["code"] for g in got] == ["CN123456789"]


def test_partial_code_when_letters_read_as_digits():
    """12/04 진단: OCR이 앞 영문 2자를 숫자로 읽음 → '??'+9자리, 탭 2에 뒤 9자리가 같은 코드가 하나면 그것. 가상 값."""
    from app.a2_registry.drive_import.shipping_decl import fix_factory_code, resolve_partial

    part = fix_factory_code("74123456789")
    assert part == "??123456789"
    assert resolve_partial(part, {"TH123456789", "CN000000001"}) == "TH123456789"
    assert resolve_partial(part, {"TH123456789", "VN123456789"}) == ""  # 여럿이면 안 고름
    assert resolve_partial(part, set()) == ""
