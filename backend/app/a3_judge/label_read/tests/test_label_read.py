"""라벨 읽기 뼈대 — 가짜 OCR·가짜 드라이브(네트워크 없음). 라벨 글자는 가상(가상 회사·가상 모델)."""

from io import BytesIO

import pytest
from openpyxl import Workbook
from openpyxl.drawing.image import Image as XlImage
from PIL import Image

from app.a3_judge.label_read import ocr, service
from app.a3_judge.label_read.fields import label_score, parse_fields, split_items
from app.a3_judge.label_read.media import extract_media
from app.a3_judge.model_docs import service as model_docs

LABEL_LINES = [
    "전기용품 및 생활용품 안전관리법, 식품위생법에 의한 한글 표시 사항",
    "• 제품명 : 전기주전자 • 모델명 : DEMO-K01",
    "• 정격전압 : 220V / 60Hz • 소비전력 : 800W",
    "• 안전인증번호 : DEMO-0000-0000",
    "• 재질 : 304 스테인레스, 강화유리",
    "• 제조자 : VIRTUAL KETTLE FACTORY CO., LTD.",
    "• 제조국 : 중국 • 제조년월 : 별도표기",
    "• 수입/판매원 : (주)가상화주 • 고객센터(A/S) : 000-0000-0000",
]


def _png(w: int, h: int, color: str) -> bytes:
    buf = BytesIO()
    Image.new("RGB", (w, h), color).save(buf, format="PNG")
    return buf.getvalue()


def _xlsx_with(*imgs: bytes) -> bytes:
    wb = Workbook()
    ws = wb.active
    for i, b in enumerate(imgs):
        ws.add_image(XlImage(BytesIO(b)), f"{'AD'[i]}1")
    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()


@pytest.fixture()
def fake_ocr(monkeypatch):
    """흰 사진 = 라벨 글자, 회색 사진 = 현품 사진(글자 거의 없음)."""

    def engine(png: bytes):
        with Image.open(BytesIO(png)) as im:
            white = im.getpixel((0, 0)) == (255, 255, 255)
        return [{"text": t} for t in (LABEL_LINES if white else ["DEMO"])]

    monkeypatch.setattr(ocr, "ocr_engine", engine)


def test_split_items_multi_per_line():
    assert split_items("• 제품명 : 전기주전자 • 모델명 : DEMO-K01") == [
        ("제품명", "전기주전자"),
        ("모델명", "DEMO-K01"),
    ]
    assert split_items("사용상 주의사항") == []


def test_parse_fields_keeps_and_drops():
    f = parse_fields(LABEL_LINES, names=["가상화주"])
    assert f.material == "304 스테인레스, 강화유리"
    assert f.maker == "VIRTUAL KETTLE FACTORY CO., LTD." and f.model == "DEMO-K01"
    assert f.dropped == 3  # 안전인증번호·수입/판매원·고객센터 값은 버림
    dumped = f.model_dump_json()
    assert "가상화주" not in dumped and "000-0000-0000" not in dumped and "DEMO-0000" not in dumped
    assert f.origin == "중국" and f.unknown_items == []  # 정격전압 등은 아는 항목(안 씀)
    g = parse_fields(["• 포장재질 : 종이", "• 사용연령 : 전연령"], names=[])
    assert (
        g.unknown_items == ["사용연령"] and g.material == ""
    )  # 포장재질은 제품 재질이 아님, 모르는 항목은 이름만


def test_masks_kept_values_too():
    f = parse_fields(["• 제조자 : 가상화주 공장"], names=["가상화주"])
    assert f.maker == "[화주] 공장"


def test_label_score_prefers_label():
    assert label_score(LABEL_LINES) > label_score(["DEMO"])


def test_excel_images_extracted():
    m = extract_media("x.xlsx", _xlsx_with(_png(300, 250, "white"), _png(300, 250, "gray")))
    assert m.kind == "excel" and len(m.images) == 2


def test_upscale_small_image():
    big = ocr.prepare(_png(385, 317, "white"))
    with Image.open(BytesIO(big)) as im:
        assert min(im.size) >= ocr.UPSCALE_TO


def test_read_label_lines_picks_label_photo(fake_ocr):
    data = _xlsx_with(_png(300, 250, "gray"), _png(300, 250, "white"))
    lines, src, notes = service.read_label_lines([("DEMO-K01.xlsx", data)])
    assert lines == LABEL_LINES and src == "DEMO-K01.xlsx" and notes == []


def test_no_ocr_pc_gives_reason(monkeypatch):
    monkeypatch.setattr(ocr, "ocr_engine", lambda png: None)
    lines, _src, notes = service.read_label_lines([("a.xlsx", _xlsx_with(_png(100, 100, "white")))])
    assert lines == [] and "Windows OCR" in notes[0]


def test_read_model_label_end_to_end(fake_ocr, monkeypatch):
    data = _xlsx_with(_png(300, 250, "white"))
    monkeypatch.setattr(
        model_docs,
        "find_model_docs",
        lambda s, m, *_: {
            "ok": True,
            "files": [{"id": "f1", "name": "DEMO-K01 라벨.xlsx", "kind": "excel"}],
        },
    )
    monkeypatch.setattr(model_docs, "fetch_for_server", lambda fid: ("DEMO-K01 라벨.xlsx", data))
    monkeypatch.setattr("app.a3_judge.label_read.fields.all_names", lambda: ["가상화주"])
    out = service.read_model_label("A", "DEMO-K01")
    assert out.ok and out.fields and out.fields.material == "304 스테인레스, 강화유리"
    assert "가상화주" not in out.model_dump_json()


def test_no_model_docs():
    out = service.read_model_label("A", "")
    assert not out.ok and out.reason


def test_ocr_without_bullets_and_typos():
    """OCR이 '•'를 못 읽고, 콜론을 ;로, 항목 이름을 한 글자 틀려도 읽는다(11/30 예시 파일 시험 결과 반영)."""
    lines = [
        "제품명 : 전기주전자 모델명 : DEMO-K01",
        "정격전암 : 220V / 60Hz 소비전력 : 800W",
        "제조자 ; VIRTUAL KETTLE FACTORY",
        "제조국 : 중국 세조년월 : 별도표기",
        "재질 : 304 스테인리스. 강화유리",
        "수입/판매원 : (주)가상화주 고객센터(A/S) : 000-0000-0000",
    ]
    f = parse_fields(lines, names=["가상화주"])
    assert (f.product_name, f.model, f.maker, f.origin) == (
        "전기주전자",
        "DEMO-K01",
        "VIRTUAL KETTLE FACTORY",
        "중국",
    )
    assert f.material == "304 스테인리스. 강화유리"
    assert f.dropped == 2 and f.unknown_items == []  # 정격전압·소비전력·제조년월은 아는 항목(안 씀)
    assert "가상화주" not in f.model_dump_json()


def test_real_ocr_shape_colon_misread():
    """11/30 PC 시험의 실제 OCR 모양(값은 가상): 콜론을 '•.'·'.'로 읽거나 빼먹고, '모델명'을 '오일영'으로 읽음."""
    lines = [
        "전기용품 및 생활용품 안전관리법, 전파법, 식품위생법에 의한 한글 표시 사항",
        "• 제품명 •. 전기주전자 • 오일영 . DEMO-K01",
        "• 정격전암: 22W / 60Hz •소비전력 : 800`/.l",
        "• 전자파식별부호 : DEMO-0000",
        "• 안전인증번호 : DEMO-0001",
        "• 재질 : 304 스테인리스. 강화유리",
        "• 제조자 VIRTUAL KETTLE FACTORY CO.. Ltd",
        "• 제조국 • 중국",
        "• 제조년월 • 별도표기",
        "• 수입/판매원 . (주)가상화주",
        "• 고객센터(A/S) : 000-0000-0000 • 반품 및 교환 : 구입처",
        "• 220V 전용제퓽입니다.",
    ]
    f = parse_fields(lines, names=["가상화주"], expect_model="DEMO-K01")
    assert f.product_name == "전기주전자" and f.origin == "중국"
    assert f.maker == "VIRTUAL KETTLE FACTORY CO.. Ltd"
    assert f.model == "DEMO-K01" and f.model_confirmed  # 항목 이름이 깨져도 아는 모델 코드로 확인
    assert f.material == "304 스테인리스. 강화유리"
    assert f.dropped == 4  # 전자파식별부호·안전인증번호·수입/판매원·고객센터
    dumped = f.model_dump_json()
    assert "가상화주" not in dumped and "000-0000" not in dumped and "DEMO-0001" not in dumped
    assert f.unknown_items == ["오일영"]  # 모르는 이름은 이름만


def test_model_not_in_label():
    f = parse_fields(["• 제품명 : 전기주전자"], names=[], expect_model="DEMO-K99")
    assert not f.model_confirmed and f.model == ""


def test_maker_name_variant_and_titles():
    """11/30 A사 라벨 확인: 제조자 항목명 '제조회사', 제목 두 가지."""
    f = parse_fields(["• 제조회사 : VIRTUAL CERAMIC CO., LTD.", "• 재질 : 도자기제"], names=[])
    assert f.maker == "VIRTUAL CERAMIC CO., LTD." and f.material == "도자기제"
    assert label_score(["식품표시광고법에 의한 한글 표시사항"]) > 0
    assert label_score(["전기용품 및 생활용품 안전 관리법/식품 위생법에 의한 표시"]) > 0
