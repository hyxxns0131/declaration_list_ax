"""선적서류 번호 읽기(bl_read) — 제목·양식에 기대지 않는 B/L·인보이스 번호 찾기. 순수 함수, 가상 번호만."""

from app.a4_settings.drive_folders import bl_read as br

BL1, BL2, BL3 = "FGLGZ2611010", "SHAZ26110042", "NBOX26100040"


def bl(lines, grids=()):
    return [v for v, _ in br.find_labeled(br.BL_LABEL, lines, grids)]


def test_bl_label_variants_same_line_next_line_spacing():
    assert bl([f"B/L No.: {BL1}"]) == [BL1]
    assert bl([f"BL# {BL1}"]) == [BL1]
    assert bl([f"B / L   Number : {BL1}"]) == [BL1]
    assert bl(["Bill of Lading No.", BL2]) == [BL2]  # 다음 줄
    assert bl([f"SEA WAYBILL NO {BL3}"]) == [BL3]
    assert bl([f"HBL NO.: {BL1}"]) == [BL1]
    assert bl([f"선하증권 번호 : {BL2}"]) == [BL2]  # 한글 표기
    assert bl([f"No. & Date of B/L: {BL3} 2026.12.01"]) == [BL3]
    assert bl(["B/L NO: SHAZ 26110042"]) == [BL2]  # 영문 머리와 숫자가 띄어 쓰임


def test_bl_label_in_table_right_cell_and_below_cell_and_other_sheet():
    grid_right = [["Shipper", "X"], ["선하증권번호", None, BL1]]
    grid_below = [["B/L NO.", "Vessel"], [BL2, "SAWASDEE"]]
    assert bl([], [grid_right]) == [BL1]
    assert bl([], [grid_below]) == [BL2]
    assert bl([], [[["INVOICE"]], grid_right]) == [BL1]  # 두 번째 시트


def test_bl_not_shape_filtered_but_dates_and_words_rejected():
    # 영문 길이·숫자 개수만으로 버리지 않음: 숫자만 / 짧은 영문 / 긴 영문 머리
    assert bl(["B/L NO: 123456789012"]) == ["123456789012"]
    assert bl(["B/L NO: AB1234"]) == ["AB1234"]
    assert bl(["B/L NO: MAEU2612345678"]) == ["MAEU2612345678"]
    assert bl(["B/L NO: 2026-12-01"]) == []  # 날짜
    assert bl(["B/L NO: PORT OF LOADING"]) == []  # 다른 라벨 낱말
    assert bl(["TABLE NO 123456"]) == []  # 'BL' 앞에 글자가 붙은 낱말은 표기 아님


def test_invoice_labels_and_other_numbers():
    nums = br.read_numbers(
        [
            "COMMERCIAL INVOICE",
            "No. & Date of Invoice:",
            "JHR20261201 2026.12.01",
            "P/O NO: PO7788123",
        ],
        [],
        models=["VMK-X0001AB"],
    )
    assert nums["invoice"] == ["JHR20261201"] and nums["bl"] == []
    assert "PO7788123" in nums["other"] and nums["models"] == ["VMKX0001AB"]
    assert br.find_labeled(br.INVOICE_LABEL, ["Invoice No: INV2026001"]) == [
        ("INV2026001", "같은 줄")
    ]
    assert [v for v, _ in br.find_labeled(br.INVOICE_LABEL, ["인보이스 번호", "INV2026002"])] == [
        "INV2026002"
    ]


def test_container_check_digit_and_exclusion():
    assert br.is_container("CSQU3054383")  # ISO 6346 예시(확인 숫자 맞음)
    assert not br.is_container(
        "CSQU3054384"
    )  # 확인 숫자 틀림 → 컨테이너로 보지 않음(B/L일 수 있음)
    assert br.containers("CNTR: CSQU 305438 3 / SEAL 123") == ["CSQU3054383"]
    assert br.excluded("CSQU3054383", set(), set()) == "컨테이너 번호"
    assert br.excluded("JHR20261201", {"JHR20261201"}, set()).startswith("다른 번호")
    assert br.excluded("VMKX0001AB", set(), {"VMKX0001AB"}) == "모델명"
    assert br.excluded(BL1, {"JHR20261201"}, {"VMKX0001AB"}) == ""


def test_folder_numbers_folder_segments_only():
    path = f"{BL1} VMK-X0001AB/{BL2} 외/JHR20261201 CI.xls"
    got = br.folder_numbers(path)
    assert BL1 in got and BL2 in got and "JHR20261201" not in got  # 파일 이름은 보지 않음
    assert br.folder_numbers("JHR20261201 CI.xls") == []
    assert br.folder_numbers("FGLGZ 2611010 서류/a.pdf") == [BL1]  # 띄어 쓴 번호
