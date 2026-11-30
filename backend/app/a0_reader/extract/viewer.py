"""원본 보기: 화주 정보를 검은 칸으로 가린 사본만 화면에 보낸다 (팀 규칙, HS 요청 11/30). 담당: KHS [신규]

- 원본 파일은 화면에 그대로 보내지 않는다.
- 글자 PDF: 페이지 그림에서 화주명·연락처·사업자번호 글자 위치를 덮는다(pdf.page_images와 같은 방식).
- 스캔 PDF·사진: Windows 기본 OCR(redact.ocr_lines)로 낱말 위치를 찾아 덮는다. OCR이 안 되면 보여 주지 않는다.
- 엑셀 등 그림으로 만들 수 없는 파일, 화주명 목록이 없을 때 → 보여 주지 않는다("원본 보기 제한 — 화주 정보 보호").
- 만든 사본은 DATA_DIR/redacted/<doc_id>.pdf 에 두고(원본이 바뀌면 다시 만든다) PDF 한 파일로 돌려준다.
"""

import re
from io import BytesIO
from pathlib import Path

from app.a0_reader.extract import pdf as pdf_mod
from app.a0_reader.extract import redact
from app.core import masking
from app.core.config import get_settings
from app.core.errors import AppError

MAX_PAGES = 10
RESOLUTION = 130
IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".bmp", ".tif", ".tiff", ".gif"}
RESTRICTED = "원본 보기 제한 — 화주 정보 보호"


def restricted(why: str) -> AppError:
    return AppError("original_restricted", f"{RESTRICTED}: {why}", 403)


def _cache_path(doc_id: str) -> Path:
    return get_settings().data_path / "redacted" / f"{re.sub(r'[^0-9A-Za-z_-]', '', doc_id)}.pdf"


def _to_pdf(pngs: list[bytes]) -> bytes:
    from PIL import Image

    images = [Image.open(BytesIO(p)).convert("RGB") for p in pngs]
    buf = BytesIO()
    images[0].save(buf, format="PDF", save_all=True, append_images=images[1:])
    return buf.getvalue()


def _text_pdf_pages(path: Path, names: list[str]) -> list[bytes]:
    """글자 PDF: 화주명 + 연락처 글자를 덮은 페이지 PNG."""
    import pdfplumber

    out: list[bytes] = []
    with pdfplumber.open(path) as pdf:
        for page in pdf.pages[:MAX_PAGES]:
            im = page.to_image(resolution=RESOLUTION)
            boxes = []
            for name in names:
                boxes += page.search(re.escape(name), regex=True, case=False)
            text = page.extract_text() or ""
            for a, b in masking.contact_spans(text):
                piece = text[a:b].strip()
                if piece:
                    boxes += page.search(re.escape(piece), regex=True, case=False)
            for hit in boxes:
                box = (hit["x0"] - 1, hit["top"] - 1, hit["x1"] + 1, hit["bottom"] + 1)
                im.draw_rect(box, fill=(0, 0, 0), stroke=(0, 0, 0))
            buf = BytesIO()
            im.annotated.save(buf, format="PNG")
            out.append(buf.getvalue())
    return out


def _scaled_lines(png: bytes, scale: float) -> list[dict]:
    """그림을 scale배로 키워 OCR한 뒤 낱말 좌표를 원래 크기로 되돌린다. 실패하면 빈 목록."""
    from PIL import Image

    with Image.open(BytesIO(png)) as im:
        big = im.convert("RGB").resize((int(im.width * scale), int(im.height * scale)))
        buf = BytesIO()
        big.save(buf, format="PNG")
    lines = redact.ocr_lines(buf.getvalue()) or []
    for line in lines:
        for w in line.get("words") or []:
            for k in ("x", "y", "w", "h"):
                w[k] = float(w[k]) / scale
    return lines


def _ocr_redact(png: bytes, names: list[str]) -> bytes:
    """사진·스캔 한 쪽: OCR로 화주명·연락처 낱말을 덮는다. OCR이 안 되면 restricted."""
    from PIL import Image, ImageDraw

    lines = redact.ocr_lines(png)
    if lines is None:
        raise restricted("이 PC에서 글자 위치를 찾지 못해(OCR 안 됨) 가릴 수 없습니다")
    # OCR은 그림 크기에 따라 읽는 글자가 조금씩 달라진다 → 2배로 키운 그림도 한 번 더 읽어 합친다(11/30 시험: 1군데 놓침)
    lines += _scaled_lines(png, 2.0)
    boxes = redact.find_boxes(lines, redact.name_keys(names))
    for line in lines:
        for w in line.get("words") or []:
            if masking.contact_spans(str(w.get("text", ""))):
                x, y = int(w["x"]), int(w["y"])
                boxes.append((x - 4, y - 4, x + int(w["w"]) + 4, y + int(w["h"]) + 4))
        joined = " ".join(str(w.get("text", "")) for w in line.get("words") or [])
        if masking.contact_spans(joined):  # 번호가 낱말 여러 개로 나뉜 줄은 줄 전체를 덮는다
            ws = line.get("words") or []
            if ws:
                x0 = min(int(w["x"]) for w in ws)
                y0 = min(int(w["y"]) for w in ws)
                x1 = max(int(w["x"]) + int(w["w"]) for w in ws)
                y1 = max(int(w["y"]) + int(w["h"]) for w in ws)
                boxes.append((x0 - 4, y0 - 4, x1 + 4, y1 + 4))
    with Image.open(BytesIO(png)) as im:
        im = im.convert("RGB")
        draw = ImageDraw.Draw(im)
        for b in boxes:
            draw.rectangle(b, fill=(0, 0, 0))
        buf = BytesIO()
        im.save(buf, format="PNG")
        return buf.getvalue()


def _ocr_again(png: bytes, names: list[str]) -> bytes:
    """글자 PDF 쪽: OCR이 되면 한 번 더 덮고, 안 되면 글자 위치로 덮은 것을 그대로 쓴다."""
    try:
        return _ocr_redact(png, names)
    except AppError:
        return png


def redacted_pdf(doc_id: str, path: Path) -> Path:
    """가린 사본 PDF 경로. 가릴 수 없으면 AppError(403, 원본 보기 제한)."""
    names = masking.screen_names()
    if not names:
        raise restricted("화주명 목록이 없어 가릴 수 없습니다(연결 설정에서 화주명 목록 확인)")
    ext = path.suffix.lower()
    if ext != ".pdf" and ext not in IMAGE_EXTS:
        raise restricted(
            "엑셀 등은 그림으로 가릴 수 없어 화면에 열지 않습니다(추출값은 표에서 보세요)"
        )
    out = _cache_path(doc_id)
    if out.exists() and out.stat().st_mtime >= path.stat().st_mtime:
        return out
    if ext == ".pdf":
        if pdf_mod.has_text(path):
            # 글자 위치로 덮은 뒤 OCR로 한 번 더(줄이 나뉘거나 띄어쓰기가 다른 이름까지, 11/30 시험에서 1건 남음)
            pngs = [_ocr_again(p, names) for p in _text_pdf_pages(path, names)]
        else:
            raw = pdf_mod.page_images(path, max_pages=MAX_PAGES, resolution=RESOLUTION)
            pngs = [_ocr_redact(p, names) for p in raw]
    else:
        pngs = [_ocr_redact(redact.to_png(path.read_bytes()), names)]
    if not pngs:
        raise restricted("페이지가 없습니다")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(_to_pdf(pngs))
    return out
