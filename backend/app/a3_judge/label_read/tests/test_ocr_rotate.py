"""OCR: 큰 사진은 줄이고, 글자가 적으면 돌려서 다시 읽기(12/08 LSY)."""

from io import BytesIO

from PIL import Image

from app.a3_judge.label_read import ocr


def _png(w: int, h: int) -> bytes:
    buf = BytesIO()
    Image.new("RGB", (w, h), "white").save(buf, format="PNG")
    return buf.getvalue()


def test_big_image_shrunk_to_max_side():
    out = Image.open(BytesIO(ocr.prepare(_png(5000, 3000))))
    assert max(out.size) <= ocr.MAX_SIDE


def test_rotated_retry_when_few_lines(monkeypatch):
    calls: list[tuple[int, int]] = []

    def fake(png: bytes):
        im = Image.open(BytesIO(png))
        calls.append(im.size)
        # 세로로 세운 사진(90° 돌린 것)에서만 글자가 많이 나온다고 가정
        return (
            [{"text": f"줄{i}"} for i in range(8)] if im.size[1] > im.size[0] else [{"text": "a"}]
        )

    monkeypatch.setattr(ocr, "ocr_engine", fake)
    lines = ocr.read_lines(_png(1600, 1200))
    assert len(lines or []) == 8
    assert len(calls) == 2


def test_no_ocr_pc_returns_none(monkeypatch):
    monkeypatch.setattr(ocr, "ocr_engine", lambda png: None)
    assert ocr.read_lines(_png(100, 100)) is None


def test_title_photo_beats_text_heavy_photo():
    from app.a3_judge.label_read.fields import from_title, label_score

    label = ["식품표시광고법에 의한 한글표시사항", "재질: 도자기"]
    busy = ["재질: 유리", "제품명: 그릇", "원산지: 중국", "제조원: 공장", "수입원: 회사"] * 5
    assert label_score(label) > label_score(busy)
    assert from_title(["광고 문구", "식품표시광고법에 의한 한글표시사항", "재질: 도자기"])[
        0
    ].startswith("식품표시")
