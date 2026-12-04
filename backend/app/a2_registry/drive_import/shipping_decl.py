"""선적서류 폴더의 '수입신고서' PDF → 품목코드(14자리) ↔ 영문·한글 제품명 표. 담당: LSY(탭 2, 12/04) [신규] A2-1

B사는 모델명이 없고 검역이력의 모델 칸에 14자리 품목코드(89…)가 들어간다. 이 코드는 탭 2 수입신고서 JSON에는 없고
선적서류 폴더('선적서류 공유/…/B기업/…')의 '수입신고서 N.pdf'에만 있다(LSY 확인 12/04).
수입신고서 안 모양(진단 12/04, 두 파일 같음):
    STONEWARE (CAMOMILLE/NUTMEG BABY)      ← 영문 제품명
    식탁용식기 (89xxxxxxxxxxxx)              ← 한글명 (품목코드)
- 스캔본이라 글자가 없으면 PC 안 Windows OCR(a0_reader 공개 함수, 밖으로 안 보냄)로 읽는다. Windows가 아니면 건너뜀.
- OCR 오타(U→IJ, 줄 왼쪽 잘림)가 있으므로 영문명은 흔한 오타만 고쳐 두고, 탭 4가 비슷한 정도로 맞춘다(확인 필요 표시).
- 드라이브는 읽기만. 결과는 DATA_DIR/registry_item_codes.json {화주: {품목코드: {name_en, name_ko, file_id, ocr}}}.
- 파일 이름·값은 로그에 찍지 않는다(개수만).
"""

import json
import logging
import re
import tempfile
from pathlib import Path

from app.core.config import get_settings
from app.core.storage import drive

log = logging.getLogger(__name__)

NAME_HINT = "수입신고"
# 한글명 (품목코드) — OCR이 숫자 사이에 띄어쓰기를 넣기도 한다
CODE_LINE = re.compile(r"^(?P<ko>[^()]*?)\s*\(\s*(?P<code>8\s?9(?:\s?\d){12})\s*\)")
EN_LINE = re.compile(r"^[A-Z][A-Z0-9 &,./'-]*\([A-Z0-9 &,./'-]+\)?$")
HANGUL = re.compile(r"[가-힣]")
# 영문 제품명이 아닌 줄(제조업소 이름 등): 괄호 안이 나라 이름이면 회사명으로 본다
COUNTRY = re.compile(r"\((THAILAND|CHINA|VIETNAM|KOREA|JAPAN|INDONESIA|MALAYSIA|INDIA|TAIWAN)\)$")
LOOKBACK = 3


def fix_ocr(text: str) -> str:
    """영문명 OCR 흔한 오타만: IJ→U (NIJTMEG→NUTMEG), 연속 공백 정리."""
    t = re.sub(r"IJ", "U", text.upper())
    return re.sub(r"\s+", " ", t).strip()


def parse_lines(lines: list[str]) -> dict[str, dict]:
    """줄 목록 → {품목코드: {name_en, name_ko}}. 영문명은 코드 줄 바로 앞(최대 3줄) 영문 괄호 줄."""
    tl = [x.strip() for x in lines if x and x.strip()]
    out: dict[str, dict] = {}
    for i, t in enumerate(tl):
        m = CODE_LINE.match(t)
        if not m:
            continue
        code = re.sub(r"\s", "", m.group("code"))
        en = ""
        for prev in reversed(tl[max(0, i - LOOKBACK): i]):
            if HANGUL.search(prev) or COUNTRY.search(prev.upper()):
                continue
            if EN_LINE.match(prev.upper()):
                en = fix_ocr(prev)
                break
        ko = m.group("ko").strip()
        if code not in out or (en and not out[code]["name_en"]):
            out[code] = {"name_en": en, "name_ko": ko}
    return out


def _lines_of(data: bytes) -> tuple[list[str], bool]:
    """PDF 바이트 → (줄, OCR 썼나). 글자가 없으면 PC 안 OCR."""
    import pdfplumber

    from app.a0_reader.extract.pdf import page_images
    from app.a0_reader.extract.redact import ocr_lines, to_png

    tmp = Path(tempfile.gettempdir()) / f"reg_decl_{id(data)}.pdf"
    tmp.write_bytes(data)
    try:
        with pdfplumber.open(tmp) as pdf:
            text = "\n".join(pg.extract_text() or "" for pg in pdf.pages)
        lines = [x for x in text.splitlines() if x.strip()]
        if lines:
            return lines, False
        out: list[str] = []
        for img in page_images(tmp, max_pages=10, resolution=200):
            out += [str(x.get("text") or "") for x in (ocr_lines(to_png(img)) or [])]
        return out, True
    finally:
        tmp.unlink(missing_ok=True)


def _path() -> Path:
    return Path(get_settings().data_dir) / "registry_item_codes.json"


def _load() -> dict[str, dict[str, dict]]:
    p = _path()
    if not p.exists():
        return {}
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def item_codes(shipper_id: str) -> dict[str, dict]:
    """공개: {품목코드: {name_en, name_ko, file_id, ocr}} (탭 4 매칭용)."""
    return dict(_load().get(shipper_id, {}))


def _mine(path: list[str], shipper_id: str) -> bool:
    return any(p in (shipper_id, f"{shipper_id}기업", f"{shipper_id}사") for p in path)


def import_item_codes(shipper_id: str, force: bool = False) -> dict:
    """선적 폴더의 수입신고서 PDF를 읽어 품목코드 표를 채운다. {ok, reason, files, read, codes}."""
    folders, why = drive.shipment_folders()
    if why:
        return {"ok": False, "reason": why}
    data = _load()
    table = data.setdefault(shipper_id, {})
    done = {v.get("file_id") for v in table.values()}
    files = [
        x
        for f in folders
        if _mine(f.get("path", []), shipper_id)
        for x in f.get("files", [])
        if NAME_HINT in str(x.get("name", "")) and str(x.get("name", "")).lower().endswith(".pdf")
    ]
    read = 0
    for x in files:
        if not force and x.get("id") in done:
            continue
        got = drive.download_doc(x)
        if not got:
            continue
        lines, ocr = _lines_of(got[1])
        read += 1
        for code, v in parse_lines(lines).items():
            old = table.get(code)
            if old and old.get("name_en") and not v["name_en"]:
                continue
            table[code] = {**v, "file_id": x.get("id", ""), "ocr": ocr}
    _path().parent.mkdir(parents=True, exist_ok=True)
    _path().write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    log.info("shipping decl %s: %d files, %d read, %d codes", shipper_id, len(files), read, len(table))
    return {"ok": True, "reason": "", "files": len(files), "read": read, "codes": len(table)}
