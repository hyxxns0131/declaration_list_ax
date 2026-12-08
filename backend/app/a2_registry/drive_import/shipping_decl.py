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

from app.a2_registry.drive_import import progress
from app.a3_judge.model_docs.service import shipper_folder_name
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
# 해외제조업소 등록번호: 영문 2자 + 숫자 9자(LSY 확인 12/04). OCR이 사이에 띄어쓰기·하이픈을 넣기도 한다
FACTORY_CODE = re.compile(r"(?<![A-Z0-9])([A-Z]{2})[\s-]?(\d{9})(?![0-9])")
FACTORY_NAME = re.compile(
    r"[A-Z][A-Z0-9 &,.'-]*\((?:THAILAND|CHINA|VIETNAM|KOREA|JAPAN|INDONESIA|MALAYSIA|INDIA|TAIWAN)\)",
    re.I,
)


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
        for prev in reversed(tl[max(0, i - LOOKBACK) : i]):
            if HANGUL.search(prev) or COUNTRY.search(prev.upper()):
                continue
            if EN_LINE.match(prev.upper()):
                en = fix_ocr(prev)
                break
        ko = m.group("ko").strip()
        if code not in out or (en and not out[code]["name_en"]):
            out[code] = {"name_en": en, "name_ko": ko}
    return out


TO_LETTER = str.maketrans({"0": "O", "1": "I", "2": "Z", "5": "S", "8": "B", "6": "G"})
TO_DIGIT = str.maketrans(
    {"O": "0", "D": "0", "Q": "0", "I": "1", "L": "1", "Z": "2", "S": "5", "B": "8", "G": "6"}
)
FACTORY_LABELS = ("해외제조업소", "해외작업장", "제조업소")


def fix_factory_code(token: str) -> str:
    """OCR 글자 → 등록번호(영문 2 + 숫자 9) 모양이면 그 값, 아니면 ''. 앞 2자는 숫자→영문, 뒤 9자는 영문→숫자로 고친다."""
    t = re.sub(r"[^A-Z0-9]", "", token.upper())
    if len(t) != 11:
        return ""
    t = t[:2].translate(TO_LETTER) + t[2:].translate(TO_DIGIT)
    if re.fullmatch(r"[A-Z]{2}\d{9}", t):
        return t
    # 앞 영문 2자를 OCR이 다른 숫자로 읽음(12/04 진단: '등록번호 99999999999') → 뒤 9자리만 믿고 '??'로 남긴다.
    # 탭 2에 등록된 코드 중 뒤 9자리가 같은 것이 하나면 그것으로 바꾼다(resolve_partial).
    return "??" + t[2:] if re.fullmatch(r"\d{9}", t[2:]) else ""


def resolve_partial(code: str, known: set[str]) -> str:
    """'??'+숫자 9자리 → 탭 2에 아는 코드 중 뒤 9자리가 같은 유일한 코드. 없거나 여럿이면 ''."""
    if not code.startswith("??"):
        return code
    hits = {k for k in known if len(k) == 11 and k[2:] == code[2:]}
    return hits.pop() if len(hits) == 1 else ""


def _known_codes() -> set[str]:
    from app.core.storage import work_db_more as store

    out = {str(f.get("code", "")).upper() for f in store.list_factories()}
    out |= {str(p.get("maker_code", "")).upper() for p in store.list_products()}
    out |= {str(r.factory_code or "").upper() for r, _ in store.list_records()}
    return {c for c in out if c}


def _after(line: str, label: str) -> str:
    return line.split(label, 1)[1].strip(" :|") if label in line else ""


def _code_in(line: str) -> str:
    """한 줄에서 등록번호 모양 찾기(조각 2~3개로 끊긴 것도)."""
    words = line.replace("|", " ").split()
    for i in range(len(words)):
        for n in (1, 2, 3):
            code = fix_factory_code("".join(words[i : i + n]))
            if code:
                return code
    return ""


def _by_labels(tl: list[str]) -> list[dict]:
    """양식 칸 이름으로(LSY 12/04 화면): '해외제조업소 | 등록번호 XX000000000 | 회사명 … / 주소 …'.
    OCR은 칸 이름과 값을 다른 줄로 읽기도 하므로 '등록번호' 줄부터 아래 5줄 안에서 번호를 찾는다.
    '사업자등록번호'(수입자 칸, 해외제조업소보다 위)는 건너뛴다."""
    out = []
    for i, t in enumerate(tl):
        if "등록번호" not in t or "사업자" in t:
            continue
        near = "".join(tl[max(0, i - 3) : i + 3]).replace(
            " ", ""
        )  # OCR '해외 제조업소'처럼 띄어 읽음
        if not any(lb in near for lb in FACTORY_LABELS):
            continue
        window = tl[i : i + 6]
        code = next(
            (
                c
                for x in window
                if "사업자" not in x
                for c in [_code_in(_after(x, "등록번호") or x)]
                if c
            ),
            "",
        )
        if not code:
            continue
        name = next((_after(x, "회사명") for x in window if "회사명" in x), "")
        address = next((_after(x, "주소") for x in window if "주소" in x), "")
        out.append({"code": code, "name": name, "address": address})
    return out


def parse_factories(lines: list[str]) -> list[dict]:
    """줄 목록 → [{code, name, address}]. ① 양식 칸 이름(등록번호·회사명·주소)으로 → 없으면 ② 문서 어디서든
    영문 2 + 숫자 9 번호, 이름 = '회사명 (나라)' 줄, 주소 = 다음 줄(하나씩일 때만 짝짓기)."""
    tl = [x.strip() for x in lines if x and x.strip()]
    got = _by_labels(tl)
    if got:
        return list({g["code"]: g for g in got}.values())
    codes = list(dict.fromkeys(a + b for t in tl for a, b in FACTORY_CODE.findall(t.upper())))
    names = []
    for i, t in enumerate(tl):
        m = FACTORY_NAME.search(t)
        if m and not HANGUL.search(m.group(0)):
            addr = tl[i + 1] if i + 1 < len(tl) and not HANGUL.search(tl[i + 1]) else ""
            names.append((m.group(0).strip(), addr))
    names = list(dict.fromkeys(names))
    one = len(codes) == 1 and len(names) == 1  # 하나씩일 때만 짝짓는다(보수적)
    return [
        {"code": c, "name": names[0][0] if one else "", "address": names[0][1] if one else ""}
        for c in codes
    ]


def factory_addresses(lines: list[str]) -> list[str]:
    """'회사명 (나라)' 줄 다음 줄 주소들(중복 없이). 번호가 없어도 쓴다."""
    tl = [x.strip() for x in lines if x and x.strip()]
    out = []
    for i, t in enumerate(tl):
        if FACTORY_NAME.search(t) and i + 1 < len(tl) and not HANGUL.search(tl[i + 1]):
            out.append(tl[i + 1])
    return list(dict.fromkeys(out))


def _fpath() -> Path:
    return Path(get_settings().data_dir) / "registry_decl_factories.json"


def decl_factories() -> dict[str, dict]:
    """공개: 선적서류 수입신고서에서 찾은 해외제조업소 {등록번호: {name, address, shipper}} (탭 2 공장 목록용)."""
    p = _fpath()
    if not p.exists():
        return {}
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _lines_of(data: bytes, name: str = "x.pdf") -> tuple[list[str], bool]:
    """PDF 바이트 → (줄, OCR 썼나). 글자가 없으면 PC 안 OCR.
    png 등 사진은 현품 사진·라벨이라 읽지 않는다(LSY 정정 12/04)."""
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
    return shipper_folder_name(shipper_id) in path


def import_item_codes(shipper_id: str, force: bool = False) -> dict:
    """선적 폴더의 수입신고서 PDF를 읽어 품목코드 표를 채운다. {ok, reason, files, read, codes}."""
    folders, why = drive.shipment_folders()
    if why:
        return {"ok": False, "reason": why}
    data = _load()
    table = data.setdefault(shipper_id, {})
    # 이미 읽은 파일(id → 수정 시각): 코드가 안 나온 파일도 다시 OCR하지 않는다(12/04 속도)
    read_log: dict[str, str] = data.setdefault("_read", {}).setdefault(shipper_id, {})
    files = [
        x
        for f in folders
        if _mine(f.get("path", []), shipper_id)
        for x in f.get("files", [])
        if NAME_HINT in str(x.get("name", "")) and str(x.get("name", "")).lower().endswith(".pdf")
    ]
    read = 0
    facs = decl_factories()
    known = _known_codes()
    for i, x in enumerate(files):
        progress.set_progress(shipper_id, "item_codes", i, len(files))
        stamp = str(x.get("modifiedTime", "1"))
        if not force and read_log.get(str(x.get("id"))) == stamp:
            continue
        got = drive.download_doc(x)
        if not got:
            continue
        lines, ocr = _lines_of(got[1], str(x.get("name", "")))
        read += 1
        read_log[str(x.get("id"))] = stamp
        for code, v in parse_lines(lines).items():
            old = table.get(code)
            if old and old.get("name_en") and not v["name_en"]:
                continue
            table[code] = {**v, "file_id": x.get("id", ""), "ocr": ocr}
        # 공장 주소(이름은 가명일 수 있어 주소로 맞춘다, 12/04): 신고서에 공장이 하나면 그 신고서 품목코드들에 붙인다
        addrs = list(
            dict.fromkeys(
                [f["address"] for f in parse_factories(lines) if f["address"]]
                or factory_addresses(lines)
            )
        )
        if len(addrs) == 1:
            for code in parse_lines(lines):
                table[code]["factory_address"] = addrs[0]
        found = []
        for fac in parse_factories(lines):
            code = resolve_partial(fac["code"], known)
            if not code:
                continue  # 앞 2자를 못 읽고 탭 2에도 없는 번호는 넣지 않는다(확인 필요)
            found.append(code)
            cur = facs.setdefault(code, {"name": "", "address": "", "shipper": shipper_id})
            cur["name"] = cur["name"] or fac["name"]
            cur["address"] = cur["address"] or fac["address"]
        if (
            len(set(found)) == 1
        ):  # 신고서에 공장이 하나면 그 품목코드들에 업소코드도 붙인다(탭 4 실적 고르기용)
            for code in parse_lines(lines):
                table[code]["factory_code"] = found[0]
    _path().parent.mkdir(parents=True, exist_ok=True)
    _path().write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    _fpath().write_text(json.dumps(facs, ensure_ascii=False, indent=1), encoding="utf-8")
    log.info(
        "shipping decl %s: %d files, %d read, %d codes", shipper_id, len(files), read, len(table)
    )
    return {
        "ok": True,
        "reason": "",
        "files": len(files),
        "read": read,
        "codes": len(table),
        "factories": len(facs),
    }
