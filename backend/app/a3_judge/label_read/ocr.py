"""사진 → 글자 줄(OCR). 담당: LSY [신규] — 기능 1의 Windows 기본 OCR(a0_reader/extract/redact.ocr_lines)을 그대로 쓴다.

- Windows PC에서만 된다. 아니면 None → "OCR이 안 되는 PC" 이유를 돌려준다(사진은 외부로 보내지 않음).
- 작은 사진(라벨 캡처가 400px 안팎)은 OCR 전에 키운다(UPSCALE_TO). 숫자는 설정이 아니라 화면 품질용 값.
- OCR 글자는 메모리에서만 쓰고 파일·로그에 남기지 않는다.
시험에서는 ocr_engine을 가짜로 바꿔 끼운다(이 작업 환경은 리눅스).
"""

from collections.abc import Callable
from io import BytesIO

UPSCALE_TO = 1200  # 짧은 변이 이 값보다 작으면 이만큼 키운다(작은 한글 OCR 오류 줄이기)
# Windows OCR이 받는 사진 최대 변(OcrEngine.MaxImageDimension) — 넘으면 글자를 거의 못 읽음. 값은 Windows 버전마다 다를 수 있어 확인 필요(12/08 LSY)
MAX_SIDE = 2600
# 읽은 줄이 이보다 적으면 사진이 옆으로 누운 것일 수 있어 90°·270° 돌려 한 번 더 읽고 많이 나온 쪽을 쓴다(12/08 LSY, 엑셀 속 라벨 사진 5장에서 8줄만 읽힘)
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


def read_lines(image: bytes) -> list[str] | None:
    """사진 1장 → 글자 줄. OCR이 안 되면 None."""
    best: list[str] | None = None
    for angle in (0, 90, 270):
        try:
            got = ocr_engine(prepare(image, angle))
        except Exception:
            got = None
        if got is None:
            if angle == 0:
                return None  # OCR 자체가 안 되는 PC
            continue
        lines = [str(ln.get("text", "")).strip() for ln in got if str(ln.get("text", "")).strip()]
        if best is None or len(lines) > len(best):
            best = lines
        if len(best) >= FEW_LINES:
            break
    return best
