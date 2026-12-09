"""모델 자료 파일 → 사진(이미지)·글자 꺼내기. 순수 함수(파일 바이트만 받음). 담당: LSY [신규]

- 엑셀(xlsx): 칸 글자 + 붙어 있는 사진(xl/media/*)을 꺼낸다. 라벨이 사진으로 붙어 있는 경우가 많다(11/30 확인).
- PDF: 글자 층이 있으면 그 글자, 없으면(스캔본) 쪽 이미지.
- 사진 파일(png·jpg): 그대로.
메모리에서만 다룬다. PDF 읽기 함수가 파일 경로를 받아서 잠깐 임시 파일을 쓰고 바로 지운다(기존 redact.py와 같은 방식).
"""

import tempfile
import uuid
import zipfile
from io import BytesIO
from pathlib import Path

from pydantic import BaseModel
from pydantic import Field as PField

IMAGE_EXT = (".png", ".jpg", ".jpeg", ".bmp", ".gif", ".webp", ".tif", ".tiff")


class Media(BaseModel):
    kind: str  # excel · pdf · image · other
    texts: list[str] = PField(default_factory=list)  # 글자 층(엑셀 칸·PDF 글자). 줄 단위
    images: list[bytes] = PField(default_factory=list)  # OCR할 사진


def _excel(data: bytes) -> Media:
    out = Media(kind="excel")
    with zipfile.ZipFile(BytesIO(data)) as z:
        names = sorted(
            n for n in z.namelist() if n.startswith("xl/media/") and n.lower().endswith(IMAGE_EXT)
        )
        out.images = [z.read(n) for n in names]
    try:
        from openpyxl import load_workbook

        wb = load_workbook(BytesIO(data), read_only=True, data_only=True)
        for ws in wb.worksheets:
            for row in ws.iter_rows(values_only=True):
                cells = [str(c).strip() for c in row if c is not None and str(c).strip()]
                if cells:
                    out.texts.append(" ".join(cells))
    except Exception:  # 칸 글자를 못 읽어도 사진은 계속 쓴다
        pass
    return out


def _pdf(data: bytes) -> Media:
    from app.a0_reader.extract.pdf import page_images, read_pdf  # 기능 1 공개 함수

    out = Media(kind="pdf")
    tmp = Path(tempfile.gettempdir()) / f"dl_label_{uuid.uuid4().hex}.pdf"
    try:
        tmp.write_bytes(data)
        _grid, text = read_pdf(tmp)
        out.texts = [ln.strip() for ln in text.splitlines() if ln.strip()]
        if not out.texts:  # 스캔본 → 쪽 이미지로 OCR
            out.images = page_images(tmp, max_pages=3, resolution=200)
    except Exception:
        return Media(kind="pdf")
    finally:
        tmp.unlink(missing_ok=True)
    return out


def extract_media(name: str, data: bytes) -> Media:
    low = name.lower()
    if low.endswith((".xlsx", ".xlsm")):
        return _excel(data)
    if low.endswith(".pdf"):
        return _pdf(data)
    if low.endswith(IMAGE_EXT):
        return Media(kind="image", images=[data])
    return Media(kind="other")
