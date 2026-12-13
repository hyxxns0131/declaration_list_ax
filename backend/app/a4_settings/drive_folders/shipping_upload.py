"""'자료 폴더 정리'에 선적서류 함께 올리기(12/10 HS, 12/11 경로): 파일 내용으로 서류 종류·B/L을 확인해 화주 폴더 / 선적서류 / {B/L} 폴더에 사본.
담당: JUJ (A4-1). 참고자료 흐름(reference_upload: 분류 → 미리보기 key → [사본 저장])을 그대로 쓰고, 파일마다 선적서류인지만 여기서 정한다.

- 서류 종류: 파일 '내용'으로 정한다 — 엑셀 시트 첫머리 제목·시트 이름, 글자 PDF 첫머리, 글자 없는 PDF는 PC 안 OCR.
  판별 함수는 A0 판독(a0_reader classify·extract)의 것을 그대로 쓴다. 파일 이름은 보조 근거만(이름만으로 확정하지 않음):
  내용과 이름이 다르거나, 이름은 선적서류인데 내용으로 확인하지 못하면 그 파일만 확인 필요.
  내용이 선적서류(CI·PL·B/L·C/O·입고리스트)가 아니면 기존 참고자료 분류로 넘긴다.
- B/L: 내용의 B/L 번호 칸, 내용에 적힌 B/L 번호(같이 고른 B/L 서류·이 화주에 등록된 선적 건), 인보이스 번호로 이어지는
  같이 고른 서류·등록된 선적 건(기존 등록 정보). 후보가 하나일 때만 정한다. 없거나 여러 개면 그 파일만 보류하고
  담당자가 B/L을 고르거나 입력한다(내용 근거와 다른 B/L은 받지 않음). 파일 이름의 B/L은 내용과 다를 때 확인 필요로만 쓴다.
- 저장 자리(12/11 HS): 연결된 화주 폴더 / 선적서류 / {B/L 폴더} / 내부 파일(하위 폴더 구조 그대로). 같은 B/L 폴더
  (이름이 같거나 이름 안에 그 B/L 번호, 또는 같은 내용 파일이 있는 폴더)가 하나면 재사용 — 선적서류 안과 예전 자리(화주 폴더
  바로 아래, 과거 자료) 둘 다 본다. 여러 개면 고르지 않음, 처리완료 폴더에만 있으면 확인 필요.
  화주 바로 아래·제품 자료·결과물·처리완료에는 새로 만들지 않는다(처리 완료 뒤 옮기는 것은 a1_history/archive 그대로).
- 내용 글자는 서버 메모리(sha256별)에만 두고 화면·로그로 보내지 않는다. AI·외부 전송 없음.
"""

import hashlib
import re
import tempfile
from dataclasses import dataclass
from pathlib import Path
from threading import Lock

from app.a0_reader.classify.service import classify_by_content, classify_by_name
from app.a0_reader.extract.excel import read_excel_sheets
from app.a0_reader.extract.grid_parse import parse_grid
from app.a0_reader.extract.service import bl_from_filename
from app.a4_settings.drive_folders import bl_read
from app.core.errors import AppError
from app.core.storage import drive

SHIPPING = ("CI", "PL", "BL", "CO", "INTAKE_LIST")
LABELS = {
    "CI": "인보이스(CI)",
    "PL": "패킹리스트(PL)",
    "BL": "B/L",
    "CO": "원산지증명서(C/O)",
    "INTAKE_LIST": "입고리스트",
}
EXCEL_EXT = {"xlsx", "xlsm", "xls"}
IMAGE_EXT = {"png", "jpg", "jpeg"}
SHIP_EXT = EXCEL_EXT | {"pdf"} | IMAGE_EXT
_BL_RE = re.compile(r"[A-Z0-9]{6,25}")  # 값 검사만(영문·숫자 6~25자). 모양으로 B/L을 고르지 않음
_MAX_TEXT = 200_000
_CACHE_MAX = 300

_CACHE: dict[str, dict] = {}
_CACHE_LOCK = Lock()


def norm_bl(value: object) -> str:
    """B/L 번호 비교용: 영문 대문자·숫자만."""
    return re.sub(r"[^A-Z0-9]", "", str(value or "").upper())


def _squash(text: str) -> str:
    return re.sub(r"[^A-Z0-9]", "", text.upper())[:_MAX_TEXT]


def _name_type(name: str) -> str | None:
    t = classify_by_name(name)
    return t if t in SHIPPING else None


def _read(path: Path, ext: str) -> tuple[list[tuple[str, str]], dict[str, str], str, bool, dict]:
    """→ ([(내용 종류, 근거)], {bl_no, invoice_no}, 전체 글자, OCR 썼는지, 번호들(bl_read.read_numbers)). 읽지 못하면 예외.
    번호는 모든 시트·모든 줄·표 칸에서 찾는다(제목·첫머리에 기대지 않음, 12/11)."""
    found: list[tuple[str, str]] = []
    head: dict[str, str] = {}
    texts: list[str] = []
    ocr = False
    lines: list[str] = []
    grids: list[list[list[object]]] = []
    models: list[str] = []
    if ext in EXCEL_EXT:
        for sheet, grid in read_excel_sheets(path):
            res = parse_grid(grid)
            t = classify_by_content(res.head_text)
            if t:
                found.append((t, f"시트 '{sheet}' 첫머리 제목"))
            else:
                by_sheet = classify_by_name(f"{sheet}.xlsx")
                if by_sheet in ("CI", "PL"):
                    found.append((by_sheet, f"시트 이름 '{sheet}'"))
            for k in ("bl_no", "invoice_no"):
                if res.head.get(k) and k not in head:
                    head[k] = str(res.head[k])
            texts.append(" ".join(str(c) for row in grid for c in row if c is not None))
            grids.append(grid)
            lines += [" | ".join(str(c) for c in row if c not in (None, "")) for row in grid]
            models += [ln.model for ln in res.lines if ln.model]
    elif ext == "pdf":
        from app.a0_reader.extract.pdf import read_pdf

        grid, text = read_pdf(path)
        res = parse_grid(grid)
        models += [ln.model for ln in res.lines if ln.model]
        if text.strip():
            lines += text.splitlines()
            grids.append(grid)
            t = classify_by_content(res.head_text or text[:300])
            if t:
                found.append((t, "PDF 첫머리 글자"))
            else:  # 제목이 첫머리가 아닌 양식(실제 원산지증명서: 제목이 본문 뒤쪽, 12/11) — 같은 판별을 본문 전체에
                t = classify_by_content(text)
                if t:
                    found.append((t, "PDF 본문 글자(첫머리 아님)"))
            texts.append(text)
        else:
            scan = _ocr(path)
            ocr = bool(scan)
            lines += scan  # 번호 찾기도 OCR 글자로(PC 안)
            t = classify_by_content(" ".join(scan[:8])) if scan else None
            if t:
                found.append((t, "스캔 PDF 첫머리(PC 안 OCR)"))
            elif scan:  # 제목이 첫머리가 아닌 양식 — 같은 판별을 OCR 글자 전체에
                t = classify_by_content(" ".join(scan))
                if t:
                    found.append((t, "스캔 PDF 본문(PC 안 OCR, 첫머리 아님)"))
            texts.append(" ".join(scan))
            if t == "BL":
                from app.a0_reader.extract.scan_local import bl_from_lines

                got = bl_from_lines(scan)
                if got:
                    head["bl_no"] = got
        for k in ("bl_no", "invoice_no"):
            if res.head.get(k) and k not in head:
                head[k] = str(res.head[k])
    return found, head, " ".join(texts), ocr, bl_read.read_numbers(lines, grids, models)


def _ocr(path: Path) -> list[str]:
    """글자 없는 PDF 첫 쪽 OCR(Windows 기본 OCR, PC 안). 못 하면 []."""
    try:
        from app.a0_reader.extract.scan_local import ocr_text_lines

        return ocr_text_lines(path)
    except Exception:  # OCR 없는 PC·그림 변환 실패: 내용 확인 못함으로 둔다
        return []


def inspect_bytes(name: str, data: bytes) -> dict:
    """파일 1개 내용 확인(캐시: sha256). 화면에 돌려줄 요약 + 서버 안에서만 쓸 글자(_text)."""
    sha = hashlib.sha256(data).hexdigest()
    with _CACHE_LOCK:
        hit = _CACHE.get(sha)
    if hit is not None:
        return hit
    ext = name.rpartition(".")[2].lower() if "." in name else ""
    out: dict = {
        "sha256": sha,
        "content": [],
        "bl_no": "",
        "invoice_no": "",
        "ocr": False,
        "read_failed": False,
        "_text": "",
        "_nums": {"bl": [], "invoice": [], "other": [], "models": []},
    }
    if ext in EXCEL_EXT or ext == "pdf":
        tmp = Path(tempfile.mkdtemp(prefix="ship-inspect-"))
        path = tmp / f"file.{ext}"
        try:
            path.write_bytes(data)
            found, head, text, ocr, nums = _read(path, ext)
            out.update(
                content=found,
                bl_no=norm_bl(head.get("bl_no")),
                invoice_no=str(head.get("invoice_no") or "").strip(),
                ocr=ocr,
                _text=_squash(text),
                _nums=nums,
            )
        except Exception:  # 손상·암호 파일 등: 내용 확인 못함(원문은 남기지 않음)
            out["read_failed"] = True
        finally:
            path.unlink(missing_ok=True)
            tmp.rmdir()
    with _CACHE_LOCK:
        if len(_CACHE) >= _CACHE_MAX:
            _CACHE.pop(next(iter(_CACHE)))
        _CACHE[sha] = out
    return out


def cached(sha: str) -> dict | None:
    with _CACHE_LOCK:
        return _CACHE.get(sha)


def summary(name: str, insp: dict) -> dict:
    """화면용 요약(본문 글자 없음)."""
    return {
        "name": name,
        "sha256": insp["sha256"],
        "content_types": sorted({t for t, _ in insp["content"]}),
    }


def doc_type(name: str, insp: dict) -> tuple[str | None, list[str], list[str]]:
    """내용 → (선적서류 종류 또는 None=참고자료로, 확인 필요 이유, 근거). 'CI·PL'은 한 파일에 둘 다(시트별)."""
    ext = name.rpartition(".")[2].lower()
    name_t = _name_type(name)  # 캐시는 내용(sha256) 기준이라 이름 정보는 지금 이름으로
    kinds = {t for t, _ in insp["content"]}
    ship = sorted(kinds & set(SHIPPING), key=SHIPPING.index)
    other = sorted(kinds - set(SHIPPING))
    evidence = [f"{LABELS.get(t, t)}: {why}" for t, why in insp["content"] if t in SHIPPING]
    if not ship:
        if name_t and ext in SHIP_EXT:
            why = (
                "파일을 읽지 못함"
                if insp.get("read_failed")
                else "사진은 내용으로 확인하지 않음"
                if ext in IMAGE_EXT
                else "내용에서 서류 제목을 찾지 못함"
            )
            return (
                name_t,
                [
                    f"서류 종류 확인 필요: 파일 이름은 {LABELS[name_t]}이지만 {why}"
                    " - 파일 이름만으로 정하지 않습니다"
                ],
                [],
            )
        labeled = [v for v, _ in insp.get("_nums", {}).get("bl", [])]
        if labeled and ext in SHIP_EXT and ext not in IMAGE_EXT:
            # 제목도 이름 단서도 없지만 본문에 B/L 번호 표기가 있음(제목 없는 B/L·스캔본, 12/11) → B/L 서류로 보고 확인 필요
            return (
                "BL",
                [
                    "서류 종류 확인 필요: 서류 제목은 못 찾았지만 본문에 B/L 번호 표기"
                    f"({', '.join(labeled)})가 있어 B/L로 봄 - 확인하세요"
                ],
                [],
            )
        return None, [], []
    problems: list[str] = []
    if other:
        problems.append(f"서류 종류 확인 필요: 내용에 다른 서류({', '.join(other)})도 있음")
    if len(ship) > 1 and set(ship) != {"CI", "PL"}:
        problems.append(f"서류 종류 확인 필요: 내용에 여러 종류({', '.join(ship)})")
    if name_t and name_t not in ship:
        problems.append(
            f"서류 종류가 다름: 내용 {'·'.join(ship)}, 파일 이름 {LABELS[name_t]} - 파일을 확인하세요"
        )
    return "·".join(ship), problems, evidence


def kind_label(t: str) -> str:
    return "선적서류 " + " · ".join(LABELS.get(x, x) for x in t.split("·"))


class BlRegistry:
    """이 화주에 등록된 선적 건(a0_reader 공개 함수 list_shipments): B/L 목록, 인보이스 번호 → B/L, 다른 화주 B/L."""

    def __init__(
        self,
        bls: set[str] | None = None,
        invoices: dict[str, set[str]] | None = None,
        other: set[str] | None = None,
    ):
        self.bls = bls or set()
        self.invoices = invoices or {}
        self.other = other or set()


def bl_registry(shipper_id: str) -> BlRegistry:
    from app.a0_reader.shipments import list_shipments
    from app.a4_settings.shippers.service import list_shippers

    def read(sid: str) -> tuple[set[str], dict[str, set[str]]]:
        bls: set[str] = set()
        inv: dict[str, set[str]] = {}
        try:
            groups = list_shipments(sid)
        except Exception:  # 로컬 작업 DB를 못 읽으면 등록 근거 없이(내용·같이 고른 서류로만)
            return bls, inv
        for g in groups:
            bl = norm_bl(g.get("bl_no"))
            if not _BL_RE.fullmatch(bl):
                continue
            bls.add(bl)
            for d in (g.get("documents") or {}).values():
                no = str((d.get("values") or {}).get("invoice_no") or "").strip().upper()
                if no:
                    inv.setdefault(no, set()).add(bl)
        return bls, inv

    mine, invoices = read(shipper_id)
    other: set[str] = set()
    try:
        ids = [str(s.get("shipper_id") or s.get("id") or "") for s in list_shippers()]
    except Exception:
        ids = []
    for sid in ids:
        if sid and sid != shipper_id:
            other |= read(sid)[0]
    return BlRegistry(mine, invoices, other - mine)


def _invoices(insp: dict) -> set[str]:
    """서류 하나의 인보이스 번호들(A0 머리 칸 + 표기 뒤 값, 정규화)."""
    got = {bl_read.norm_no(insp.get("invoice_no"))} | set(insp.get("_nums", {}).get("invoice", []))
    return {v for v in got if v}


def _bl_fields(insp: dict) -> set[str]:
    """서류 하나의 B/L 번호 칸·표기 값들(A0 머리 칸 + 표기 뒤 값)."""
    got = {insp.get("bl_no") or ""} | {v for v, _ in insp.get("_nums", {}).get("bl", [])}
    return {v for v in got if _BL_RE.fullmatch(v)}


def not_bl(entries: list[dict]) -> tuple[set[str], set[str]]:
    """같이 고른 서류 전체에서 B/L이 아닌 것으로 확인된 번호(인보이스·다른 번호 표기·컨테이너)와 모델명."""
    others: set[str] = set()
    models: set[str] = set()
    for e in entries:
        nums = e["insp"].get("_nums", {})
        others |= _invoices(e["insp"]) | set(nums.get("other", []))
        models |= set(nums.get("models", []))
    return others, models


def resolve_bls(entries: list[dict], reg: BlRegistry) -> None:
    """선적서류 파일들의 B/L을 정한다(제자리 수정). entry: {name, key, insp, picked, problems, evidence} → bl, bl_options, cands.
    후보(내용 근거만, 12/11 보완 — 제목·양식에 기대지 않음):
    ① 내용 B/L 번호 칸(A0)·B/L 번호 표기 뒤 값(bl_read: 한영 표기·띄어쓰기·같은 줄·옆 칸·아래 칸·다음 줄, 모든 시트)
    ② 내용에 적힌 아는 B/L(같이 고른 서류의 B/L 칸·등록된 선적 건) ③ 인보이스 번호로 이어짐(같이 고른 서류·등록·
    그 인보이스 번호가 적힌 B/L 서류) ④ 폴더 이름의 번호가 B/L 서류(종류 B/L) 내용에도 그대로 적혀 있음(표기 없는 실제 B/L PDF).
    ②·④는 인보이스·주문·컨테이너 번호·모델명으로 확인된 값이면 쓰지 않고, ④는 CI·PL 본문에 B/L 표기 없이
    적힌 번호(품목·인보이스 쪽)도 쓰지 않는다. 폴더·파일 이름만으로는 정하지 않는다."""
    fields = {id(e): _bl_fields(e["insp"]) for e in entries}
    batch_bls = set().union(*fields.values()) if fields else set()
    by_invoice: dict[str, set[str]] = {}
    for e in entries:
        for inv in _invoices(e["insp"]):
            if fields[id(e)]:
                by_invoice.setdefault(inv, set()).update(fields[id(e)])
    others, models = not_bl(entries)
    known = batch_bls | reg.bls
    reg_inv: dict[str, set[str]] = {}
    for (
        k,
        v,
    ) in reg.invoices.items():  # 등록 정보 인보이스 번호도 영문·숫자만으로 비교('INV-7' = 'INV 7')
        reg_inv.setdefault(bl_read.norm_no(k), set()).update(v)
    cipl = [
        o
        for o in entries
        if o.get("type") in ("CI", "PL") or {t for t, _ in o["insp"]["content"]} & {"CI", "PL"}
    ]

    def in_items(bl: str) -> bool:
        """CI·PL 본문에 B/L 표기 없이 적힌 번호 = 품목(모델)·인보이스 쪽 번호로 본다(실제 서류: 폴더 이름의 모델 코드가
        CI 품목 줄·B/L 품명에 같이 적힘, 12/11). B/L 표기 뒤에 적혔으면 그 서류의 B/L 칸 값이라 빼지 않는다."""
        return any(bl in o["insp"]["_text"] and bl not in fields[id(o)] for o in cipl)

    for e in entries:
        insp = e["insp"]
        cands: dict[str, list[str]] = {}
        ocr = "(PC 안 OCR - 원본 확인)" if insp["ocr"] else ""

        def add(bl: str, why: str, cands: dict[str, list[str]] = cands) -> None:
            if _BL_RE.fullmatch(bl) and why not in cands.setdefault(bl, []):
                cands[bl].append(why)

        if insp["bl_no"]:
            add(insp["bl_no"], "내용 B/L 번호 칸" + ocr)
        for v, where in insp.get("_nums", {}).get("bl", []):
            add(v, f"내용 B/L 번호 표기({where})" + ocr)
        for bl in sorted(known):
            if (
                len(bl) >= 8
                and bl in insp["_text"]
                and bl not in fields[id(e)]  # 이 서류의 B/L 칸 값이면 이미 ①로 들어감
                and not bl_read.excluded(bl, others - batch_bls, models)
            ):
                add(
                    bl,
                    "내용에 적힌 B/L 번호("
                    + ("같이 고른 서류의 B/L 칸" if bl in batch_bls else "등록된 선적 건")
                    + ")",
                )
        for bl in (
            bl_read.folder_numbers(str(e.get("key") or e["name"])) if e.get("type") == "BL" else []
        ):
            if (
                bl in insp["_text"]
                and not bl_read.excluded(bl, others, models)
                and not in_items(bl)
            ):
                add(bl, "내용에 적힌 번호(폴더 이름의 번호와 같음)" + ocr)
        for inv in sorted(_invoices(insp)):
            for bl in sorted(by_invoice.get(inv, set()) - fields[id(e)]):
                add(bl, f"같이 고른 서류와 인보이스 번호 같음({inv})")
            for bl in sorted(reg_inv.get(inv, set())):
                add(bl, f"등록된 선적 건의 인보이스 번호({inv})")
            for o in entries:  # 이 인보이스 번호가 적힌 다른 서류(B/L 등)의 B/L 칸
                if o is not e and len(inv) >= 6 and inv in o["insp"]["_text"]:
                    for bl in sorted(fields[id(o)]):
                        add(bl, f"인보이스 번호({inv})가 적힌 {o['name']}의 B/L")
        name_bl = norm_bl(bl_from_filename(e["name"]))
        picked = norm_bl(e.get("picked"))
        e["bl"] = ""
        e["cands"] = {
            bl: list(why) for bl, why in cands.items()
        }  # 내용·등록 근거 후보(폴더 묶음 판단용)
        options = sorted(cands) or sorted({*batch_bls, *([name_bl] if name_bl else [])})
        e["bl_options"] = options
        if picked:
            if not _BL_RE.fullmatch(picked):
                e["problems"].append("지정한 B/L 번호 확인 필요(영문·숫자 6~25자)")
            elif cands and picked not in cands:
                e["problems"].append(
                    f"지정한 B/L({picked})이 내용 근거({', '.join(sorted(cands))})와 다름 - 파일을 확인하세요"
                )
            else:
                e["bl"] = picked
                e["evidence"].append(
                    f"B/L {picked}: 담당자 지정"
                    + (f" · {' · '.join(cands[picked])}" if picked in cands else "")
                )
        elif len(cands) == 1:
            bl = next(iter(cands))
            if name_bl and name_bl != bl:
                e["problems"].append(
                    f"B/L 근거가 서로 다름: {bl}(내용), {name_bl}(파일 이름) - B/L을 고르세요"
                )
                e["bl_options"] = sorted({bl, name_bl})
            else:
                e["bl"] = bl
                e["evidence"].append(f"B/L {bl}: {' · '.join(cands[bl])}")
        elif len(cands) > 1:
            e["problems"].append(f"B/L 후보가 여러 개({', '.join(sorted(cands))}) - B/L을 고르세요")
        else:
            hint = f"(파일 이름에는 {name_bl} - 이름만으로 정하지 않음)" if name_bl else ""
            e["problems"].append(f"B/L을 찾지 못함{hint} - B/L을 고르거나 입력하세요")
        if e["bl"] and e["bl"] in reg.other:
            e["problems"].append(f"다른 화주에 등록된 B/L({e['bl']}) - 화주를 확인하세요")
            e["bl"] = ""


def bl_match(folder_name: str, bl: str) -> bool:
    """폴더 이름이 이 B/L의 폴더인지: 영문·숫자만 비교해 같거나, 이름 안에 그 B/L 번호가 따로 있음(뒤에 HB 등 3자까지 허용)."""
    up = folder_name.upper()
    if norm_bl(up) == bl:
        return True
    return bool(re.search(rf"(?<![A-Z0-9]){re.escape(bl)}(?=[A-Z]{{0,3}}(?:[^A-Z0-9]|$))", up))


def bundle_bl(
    folder: str, docs: list[dict], picked: str, reg: BlRegistry
) -> tuple[str, list[str], list[str], list[str]]:
    """B/L 폴더 묶음(폴더 선택, 12/11) 하나의 B/L → (B/L, 후보, 확인 필요 이유, 근거). docs = resolve_bls를 거친 묶음 안 선적서류.
    후보 = 묶음 안 서류들의 내용·등록 근거(cands)를 모은 것. 하나일 때만 정한다. 폴더 이름은 보조 근거(이름만으로 정하지 않음):
    이름의 B/L이 내용과 다르면 확인 필요. 담당자 지정은 내용 근거가 있으면 그 안에서만 받는다."""
    cands: dict[str, list[str]] = {}
    for d in docs:
        for bl, why in (d.get("cands") or {}).items():
            for w in why:
                tag = f"{d['name']}: {w}"
                if tag not in cands.setdefault(bl, []):
                    cands[bl].append(tag)
    name_bl = norm_bl(bl_from_filename(folder))
    name_bl = name_bl if _BL_RE.fullmatch(name_bl) else ""
    not_bl_note = ""
    if name_bl:
        others, models = not_bl(docs)
        why = bl_read.excluded(name_bl, others, models)
        if why:  # 폴더 이름의 번호가 이 묶음 서류에서 인보이스·컨테이너 번호·모델명으로 확인됨 → B/L 선택지·충돌에서 뺌
            not_bl_note = f"(폴더 이름의 {name_bl}은 {why}라 B/L로 보지 않음)"
            name_bl = ""
    picked = norm_bl(picked)
    options = sorted(cands) or ([name_bl] if name_bl else [])
    problems: list[str] = []
    evidence: list[str] = []
    bl = ""
    if not docs:
        problems.append(
            "폴더 안에서 선적서류(CI·PL·B/L 등)를 내용으로 찾지 못함 - B/L을 고르거나 입력하세요"
        )
    if picked:
        if not _BL_RE.fullmatch(picked):
            problems.append("지정한 B/L 번호 확인 필요(영문·숫자 6~25자)")
        elif cands and picked not in cands:
            problems.append(
                f"지정한 B/L({picked})이 내용 근거({', '.join(sorted(cands))})와 다름 - 폴더를 확인하세요"
            )
        else:
            bl = picked
            problems = []
            evidence.append(
                f"B/L {picked}: 담당자 지정"
                + (f" · {' · '.join(cands[picked])}" if picked in cands else "")
            )
    elif len(cands) == 1:
        only = next(iter(cands))
        if name_bl and name_bl != only and any(c.isdigit() for c in name_bl):
            problems.append(
                f"B/L 근거가 서로 다름: {only}(내용), {name_bl}(폴더 이름) - B/L을 고르세요"
            )
            options = sorted({only, name_bl})
        else:
            bl = only
            evidence.append(f"B/L {only}: {' · '.join(cands[only])}")
    elif len(cands) > 1:
        problems.append(f"폴더 안 B/L 후보가 여러 개({', '.join(sorted(cands))}) - B/L을 고르세요")
    elif docs:
        hint = f"(폴더 이름에는 {name_bl} - 이름만으로 정하지 않음)" if name_bl else not_bl_note
        problems.append(f"B/L을 찾지 못함{hint} - B/L을 고르거나 입력하세요")
    if bl and bl in reg.other:
        problems.append(f"다른 화주에 등록된 B/L({bl}) - 화주를 확인하세요")
        bl = ""
    return bl, options, problems, evidence


# 접수 구조(12/11 HS): 화주 폴더 / 선적서류 / {B/L 폴더} / 내부 파일 → 완료 뒤 화주 폴더 / 처리완료 / {B/L 폴더}
# 드라이브에서 가져오기(a0_reader, PR #89)가 읽는 이름과 같은 상수 하나를 쓴다(띄어쓰기 무시 비교도 같음)
SHIP_DIR = drive.SHIPPER_SHIPPING_DIR


def squash_name(name: str) -> str:
    """폴더 이름 비교: 띄어쓰기 무시(drive_folders 목록 분류와 같은 기준)."""
    return re.sub(r"\s+", "", name)


def ship_dirs(root_children: list[dict], folder_mime: str) -> list[dict]:
    """화주 폴더 바로 아래 '선적서류' 폴더(띄어쓰기 무시)."""
    return [
        c
        for c in root_children
        if c.get("mimeType") == folder_mime
        and squash_name(str(c.get("name", ""))) == squash_name(SHIP_DIR)
    ]


@dataclass
class Place:
    """B/L 폴더 자리. parent_id = 이미 있는 B/L 폴더 ID(없으면 None), parts = 화주 폴더 기준 경로, new = 새로 만듦."""

    parent_id: str | None
    parts: tuple[str, ...]
    new: bool
    note: str = ""


def locate(
    bl: str,
    root_children: list[dict],
    ship_children: list[dict] | None,
    done_children: list[dict],
    top_area,
    folder_mime: str,
    *,
    new_name: str = "",
    same_content: list[dict] | None = None,
) -> Place:
    """같은 B/L 폴더 찾기 → Place. 찾는 곳: ① 화주 폴더 / 선적서류 안 ② 예전 자리(화주 폴더 바로 아래 접수 건 폴더 —
    과거 자료, 옮기지 않고 그대로 씀). 이름이 B/L과 맞거나(bl_match), 이름이 임의여도 안에 같은 내용(sha256) 파일이 있으면
    같은 폴더(same_content: 부르는 쪽이 찾은 폴더). 후보가 둘 이상이면 고르지 않음(bl_folder_ambiguous), 처리완료에만 있으면
    확인 필요(bl_folder_done). 없으면 선적서류 / {new_name 또는 B/L} 새 폴더(선적서류 폴더가 없으면 그것도 저장 때 만든다).
    ship_children=None: 선적서류 폴더가 없음. 화주 바로 아래·제품 자료·결과물·처리완료에는 새로 만들지 않는다."""
    ship = ship_dirs(root_children, folder_mime)
    if len(ship) > 1:
        raise AppError(
            "ship_dir_ambiguous",
            f"화주 폴더 안에 '{SHIP_DIR}' 폴더가 여러 개라 고르지 않았습니다.",
            409,
        )
    ship_name = str(ship[0]["name"]) if ship else SHIP_DIR
    hits: dict[str, tuple[str, tuple[str, ...], str]] = {}
    for c in ship_children or []:
        if c.get("mimeType") == folder_mime and bl_match(str(c["name"]), bl):
            hits[str(c["id"])] = (
                str(c["id"]),
                (ship_name, str(c["name"])),
                "선적서류 안 같은 B/L 폴더 재사용",
            )
    for c in root_children:
        if (
            c.get("mimeType") == folder_mime
            and top_area(c) == "intake"
            and squash_name(str(c.get("name", ""))) != squash_name(SHIP_DIR)
            and bl_match(str(c["name"]), bl)
        ):
            hits[str(c["id"])] = (
                str(c["id"]),
                (str(c["name"]),),
                "예전 자리(화주 폴더 바로 아래)의 같은 B/L 폴더 재사용",
            )
    for c in same_content or []:
        cid = str(c["id"])
        if cid not in hits:
            hits[cid] = (
                cid,
                (ship_name, str(c["name"])),
                "이름은 달라도 같은 내용의 파일이 있는 폴더 재사용",
            )
    if len(hits) > 1:
        raise AppError(
            "bl_folder_ambiguous", f"같은 B/L({bl}) 폴더 후보가 여러 개라 고르지 않았습니다.", 409
        )
    if hits:
        fid, parts, note = next(iter(hits.values()))
        return Place(fid, parts, False, note)
    if any(
        c.get("mimeType") == folder_mime and bl_match(str(c["name"]), bl) for c in done_children
    ):
        raise AppError(
            "bl_folder_done",
            f"처리완료 폴더에 같은 B/L({bl}) 폴더가 있습니다. 이미 처리한 건인지 확인하세요.",
            409,
        )
    return Place(None, (ship_name, new_name or bl), True, "")
