"""사진 → 글자 줄(OCR). 담당: LSY [신규] — 기능 1의 Windows 기본 OCR(a0_reader/extract/redact.ocr_lines)을 그대로 쓴다.

- Windows PC에서만 된다. 아니면 None → "OCR이 안 되는 PC" 이유를 돌려준다(사진은 외부로 보내지 않음).
- 작은 사진(라벨 캡처가 400px 안팎)은 OCR 전에 키운다(UPSCALE_TO). 숫자는 설정이 아니라 화면 품질용 값.
- OCR 글자는 메모리에서만 쓰고 파일·로그에 남기지 않는다.
시험에서는 ocr_engine을 가짜로 바꿔 끼운다(이 작업 환경은 리눅스).
"""

from collections.abc import Callable
from io import BytesIO

UPSCALE_TO = 1200  # 짧은 변이 이 값보다 작으면 이만큼 키운다(작은 한글 OCR 오류 줄이기)

OcrEngine = Callable[[bytes], list[dict] | None]


def _default_engine(png: bytes) -> list[dict] | None:
    from app.a0_reader.extract.redact import ocr_lines  # 기능 1 공개 함수

    return ocr_lines(png)


ocr_engine: OcrEngine = _default_engine


def prepare(image: bytes) -> bytes:
    """PNG로 바꾸고, 작으면 키운다."""
    from PIL import Image

    with Image.open(BytesIO(image)) as im:
        im = im.convert("RGB")
        short = min(im.size)
        if 0 < short < UPSCALE_TO:
            k = UPSCALE_TO / short
            im = im.resize((round(im.width * k), round(im.height * k)), Image.LANCZOS)
        buf = BytesIO()
        im.save(buf, format="PNG")
        return buf.getvalue()


def read_lines(image: bytes) -> list[str] | None:
    """사진 1장 → 글자 줄. OCR이 안 되면 None."""
    try:
        got = ocr_engine(prepare(image))
    except Exception:
        return None
    if got is None:
        return None
    return [str(ln.get("text", "")).strip() for ln in got if str(ln.get("text", "")).strip()]
