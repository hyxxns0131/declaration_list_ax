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


def test_garbled_text_tries_upside_down(monkeypatch):
    """12/09 B사: 뒤집힌 라벨은 줄은 많아도 한자·기호 범벅 → 180°로 돌린 쪽을 쓴다."""
    angles: list[int] = []
    real_prepare = ocr.prepare

    def prep(image: bytes, rotate: int = 0) -> bytes:
        angles.append(rotate)
        return real_prepare(image, rotate)

    def fake(png: bytes):
        if angles[-1] == 180:
            return [
                {"text": t}
                for t in [
                    "한글표시사항",
                    "재질: 도자기제",
                    "원산지: 중국",
                    "제품명: 그릇",
                    "용량: 300ml",
                ]
            ]
        return [
            {"text": t}
            for t in ["卜•x匾七 극玉 :츊正", "소부&爹별넣류%|*L뿌豈류", "(을石”맆|븦罷"] * 3
        ]

    monkeypatch.setattr(ocr, "prepare", prep)
    monkeypatch.setattr(ocr, "ocr_engine", fake)
    lines = ocr.read_lines(_png(1600, 1200)) or []
    assert lines[1] == "재질: 도자기제" and angles == [0, 90, 270, 180]


def test_tiles_cover_corners():
    """12/09: 큰 사진 귀퉁이의 작은 라벨 → 가운데 + 네 귀퉁이 조각(겹침)."""
    parts = [Image.open(BytesIO(p)) for p in ocr.tiles(_png(1000, 800))]
    assert len(parts) == 5
    assert all(p.size == (625, 500) for p in parts)  # 절반 + 겹침 25%


def test_stops_after_good_label_and_skips_tiles(monkeypatch):
    """12/09 속도: 통째로 읽은 사진에서 충분한 라벨이 나오면 남은 사진·조각은 읽지 않는다."""
    from types import SimpleNamespace

    from app.a3_judge.label_read import service

    calls: list[bytes] = []
    good = ["식품표시광고법에 의한 한글표시사항", "품명: 주방용품", "재질: 도자기제"]

    def fake_read(img: bytes, rotate: bool = True, angle0: int = 0):
        calls.append(img)
        return good if img == b"label" else ["상자 무늬"]

    monkeypatch.setattr(service, "read_lines", fake_read)
    monkeypatch.setattr(
        service,
        "extract_media",
        lambda name, data: SimpleNamespace(texts=[], images=[b"box", b"label", b"more"]),
    )
    lines, _, _ = service.read_label_lines([("x.xlsx", b"")])
    assert lines == good and calls == [b"box", b"label"]


def test_fine_tiles_3x3():
    """12/09: 2×2로 모자라면 3×3 조각(가운데 칸 포함 9개, 네 귀퉁이 끝까지)."""
    parts = ocr.tiles(_png(1200, 900), 3)
    assert len(parts) == 9


def test_title_only_still_tries_tiles(monkeypatch):
    """12/09 B사: 통째로는 깨진 제목 1줄만 → 조각을 읽어 재질 줄을 찾는다."""
    from types import SimpleNamespace

    from app.a3_judge.label_read import service

    good = ["식품표시광고법에 의한 한글표시사항", "품명: 주방용품", "재질: 도자기제"]
    tile_calls: list[int] = []

    def fake_read(img: bytes, rotate: bool = True, angle0: int = 0):
        if img == b"box":
            return ["식품표시광고법에 의한 한글표시사항"]
        tile_calls.append(1)
        return good if len(tile_calls) == 3 else []

    monkeypatch.setattr(service, "read_lines", fake_read)
    monkeypatch.setattr(service, "tiles", lambda img, grid=2: [b"t"] * 5)
    monkeypatch.setattr(
        service, "extract_media", lambda name, data: SimpleNamespace(texts=[], images=[b"box"])
    )
    lines, _, _ = service.read_label_lines([("x.jpg", b"")])
    assert lines == good


def test_tiles_use_angle_of_whole_photo(monkeypatch):
    """12/09 B사: 누운 사진은 통째로 90°에서 읽힘 → 조각도 90°로 돌려 읽는다(0°로 읽으면 0줄)."""
    seen: list[int] = []

    def engine(png: bytes):
        with Image.open(BytesIO(png)) as im:
            portrait = im.height > im.width
        seen.append(portrait)
        return [{"text": "식품표시"}] if portrait else []

    monkeypatch.setattr(ocr, "ocr_engine", engine)
    assert ocr.read_lines(_png(1600, 1200)) == ["식품표시"]  # 90° 돌려 세로 → 읽힘
    angle = ocr.LAST_ANGLE["value"]
    assert angle in (90, 270)
    assert ocr.read_lines(ocr.tiles(_png(1600, 1200))[1], rotate=False, angle0=angle) == [
        "식품표시"
    ]
