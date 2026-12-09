"""사진 → 글자 줄(OCR). 담당: LSY [신규] — 기능 1의 Windows 기본 OCR(a0_reader/extract/redact.ocr_lines)을 그대로 쓴다.

- Windows PC에서만 된다. 아니면 None → "OCR이 안 되는 PC" 이유를 돌려준다(사진은 외부로 보내지 않음).
- 작은 사진(라벨 캡처가 400px 안팎)은 OCR 전에 키운다(UPSCALE_TO). 숫자는 설정이 아니라 화면 품질용 값.
- OCR 글자는 메모리에서만 쓰고 파일·로그에 남기지 않는다.
시험에서는 ocr_engine을 가짜로 바꿔 끼운다(이 작업 환경은 리눅스).
"""

import re
from collections.abc import Callable
from io import BytesIO

UPSCALE_TO = 1200  # 짧은 변이 이 값보다 작으면 이만큼 키운다(작은 한글 OCR 오류 줄이기)
# Windows OCR이 받는 사진 최대 변(OcrEngine.MaxImageDimension) — 넘으면 글자를 거의 못 읽음. 값은 Windows 버전마다 다를 수 있어 확인 필요(12/08 LSY)
MAX_SIDE = 2600
# 읽은 줄이 이보다 적거나 글자가 깨지면(quality) 사진이 누운·뒤집힌 것일 수 있어 90°·270° 돌려 한 번 더 읽고 많이 나온 쪽을 쓴다(12/08 LSY, 엑셀 속 라벨 사진 5장에서 8줄만 읽힘)
FEW_LINES = 5

OcrEngine = Callable[[bytes], list[dict] | None]


def _default_engine(png: bytes) -> list[dict] | None:
    from app.a0_reader.extract.redact import ocr_lines  # 기능 1 공개 함수

    return ocr_lines(png)


ocr_engine: OcrEngine = _default_engine


def prepare(image: bytes, rotate: int = 0) -> bytes:
    """PNG로 바꾸고, 작으면 키우고, OCR 최대 크기를 넘으면 줄인다. rotate: 반시계 각도."""
    from PIL import Image

    with Image.open(BytesIO(image)) as im:
        im = im.convert("RGB")
        if rotate:
            im = im.rotate(rotate, expand=True)
        short = min(im.size)
        if 0 < short < UPSCALE_TO:
            k = UPSCALE_TO / short
            im = im.resize((round(im.width * k), round(im.height * k)), Image.LANCZOS)
        if max(im.size) > MAX_SIDE:
            k = MAX_SIDE / max(im.size)
            im = im.resize((round(im.width * k), round(im.height * k)), Image.LANCZOS)
        buf = BytesIO()
        im.save(buf, format="PNG")
        return buf.getvalue()


_GOOD = re.compile(r"[가-힣A-Za-z0-9]")
_BAD = re.compile(r"[\u4e00-\u9fff\u3400-\u4dbf]|[^\sㄱ-ㅎ가-힣A-Za-z0-9.,:;()\[\]/%·•\-+&'\"~*]")
GOOD_RATIO = 0.9  # 읽을 만한 글자(한글 음절·영문·숫자) 비율이 이 이상이면 더 돌려 보지 않음


def quality(lines: list[str]) -> tuple[int, float]:
    """(점수, 읽을 만한 비율). 거꾸로·옆으로 누운 사진은 OCR이 한자·기호 범벅을 내놓는다
    (12/09 B사 라벨: '卜•x匾七 극玉 :츊正') → 줄 수가 아니라 글자 품질로 고른다."""
    text = "".join(lines)
    good, bad = len(_GOOD.findall(text)), len(_BAD.findall(text))
    return good - 3 * bad, (good / (good + bad) if good + bad else 0.0)


LAST_ANGLE = {"value": 0}  # 마지막 read_lines가 고른 각도 → 같은 사진 조각도 그 각도로(12/09)


def read_lines(image: bytes, rotate: bool = True, angle0: int = 0) -> list[str] | None:
    """사진 1장 → 글자 줄. OCR이 안 되면 None.
    0°에서 읽을 만하면 끝. 아니면 90°·180°·270°도 읽어 글자 품질이 가장 좋은 쪽을 쓴다(12/09: 180° 추가).
    rotate=False면 angle0 하나만(조각은 통째 사진에서 고른 각도로 읽는다)."""
    best: tuple[int, list[str], int] | None = None
    for angle in (0, 90, 270, 180) if rotate else (angle0,):
        try:
            got = ocr_engine(prepare(image, angle))
        except Exception:
            got = None
        if got is None:
            if angle == (0 if rotate else angle0):
                return None  # OCR 자체가 안 되는 PC
            continue
        lines = [str(ln.get("text", "")).strip() for ln in got if str(ln.get("text", "")).strip()]
        score, ratio = quality(lines)
        if best is None or score > best[0]:
            best = (score, lines, angle)
        if len(lines) >= FEW_LINES and ratio >= GOOD_RATIO:
            break
    if not best:
        return None
    LAST_ANGLE["value"] = best[2]
    return best[1]


TILE_GRID = 2  # 라벨이 큰 사진의 일부일 때(상자 사진 오른쪽 위 등) 나눠 읽는 칸 수(가로·세로)
TILE_OVERLAP = 0.25  # 칸끼리 겹치는 비율 — 라벨이 칸 경계에 걸려도 한 칸에 통째로 들어오게


FINE_GRID = 3  # 2×2로도 재질 줄을 못 읽으면 3×3(더 작게 잘라 크게 읽음, 12/09 B사 상자 귀퉁이 라벨)


def tiles(image: bytes, grid: int = TILE_GRID) -> list[bytes]:
    """사진을 겹치게 나눈 조각들(2×2 + 가운데). 12/09 B사: 상자 사진 한 귀퉁이의 작은 라벨은
    통째로 읽으면 글자가 작아 깨진다 → 조각마다 키워서 다시 읽는다. 순서: 가운데 → 네 귀퉁이."""
    from PIL import Image

    with Image.open(BytesIO(image)) as im:
        im = im.convert("RGB")
        w, h = im.size
        tw, th = (
            round(w / grid * (1 + TILE_OVERLAP)),
            round(h / grid * (1 + TILE_OVERLAP)),
        )
        boxes = [((w - tw) // 2, (h - th) // 2)] if grid % 2 == 0 else []
        for gy in range(grid):
            for gx in range(grid):
                # 칸을 고르게 펼친다(첫 칸은 왼쪽·위 끝, 마지막 칸은 오른쪽·아래 끝)
                x = round((w - tw) * gx / (grid - 1))
                y = round((h - th) * gy / (grid - 1))
                boxes.append((x, y))
        out = []
        for x, y in boxes:
            buf = BytesIO()
            im.crop((x, y, x + tw, y + th)).save(buf, format="PNG")
            out.append(buf.getvalue())
        return out
