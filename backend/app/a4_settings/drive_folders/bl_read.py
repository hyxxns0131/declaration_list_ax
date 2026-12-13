"""'자료 폴더 정리' 선적서류 번호 읽기 — 제목·양식에 기대지 않는 B/L·인보이스 번호 찾기(12/11 HS). 담당: JUJ (A4-1)

A0 판독기(read_excel_sheets·read_pdf·OCR)가 읽은 글자 줄·칸을 받아 순수 함수로만 찾는다(PC 안, AI·외부 전송 없음).
- B/L: 'B/L No'·'BL#'·'B / L  Number'·'Bill of Lading No'·'Sea Waybill'·'HBL'·'MBL'·'선하증권 번호'·'비엘 번호' 등
  표기 뒤 같은 줄 → 오른쪽 칸 → 아래 칸 → 다음 줄 순서로 값을 본다. 띄어쓰기·줄바꿈·':'·'.'·'#' 차이를 무시한다.
  서류 제목('BILL OF LADING')이 없어도 표기만 있으면 찾는다. 표기조차 없는 서류(실제 B/L PDF, 12/11)는 여기서 정하지 않고
  shipping_upload가 '폴더 이름의 번호가 본문에도 있음'을 보조 근거로 쓴다.
- 다른 번호로 확인된 값(인보이스·주문·계약·L/C·씰·부킹 번호, 컨테이너 번호(ISO 6346 확인 숫자), 품목 표의 모델명)은
  B/L 후보에서 뺄 수 있도록 따로 모은다. 영문 길이·숫자 개수 같은 모양만으로 B/L을 버리지 않는다
  (값 검사는 '영문·숫자 6자 이상이고 숫자가 있음'과 날짜·금액이 아닌지뿐).
- 표기 없는 번호(free): B/L 서식 표기가 그림이라 글자층에 번호만 있는 서류(실제 B/L PDF, 12/11)를 위해 본문의 번호를 모두
  모은다. 이 값만으로는 정하지 않는다 — shipping_upload가 폴더 이름·등록 정보와 맞을 때만 쓰고, 아니면 후보로 보여 준다.
- 품목 줄 번호(items): 표에서 수량·금액 같은 숫자 칸이 2개 이상인 줄의 번호(모델·품번). B/L 후보에서 뺀다.
- OCR 혼동 글자(ocr_same): OCR이 Z↔2·O↔0처럼 잘못 읽은 번호를 다른 근거(폴더 이름 등)와 대조할 때만 쓴다.
"""

import re
from collections.abc import Iterable

# 표기(라벨). 앞뒤가 영문·숫자에 붙어 있으면 표기로 보지 않는다(예: 'TABLE NO').
_SEP = r"[\s.:#/\-_]*"
_NO = r"(?:NO\.?|NUMBER|NUM\.?|#|번호)"
BL_LABEL = re.compile(
    r"(?<![A-Z0-9가-힣])(?:"
    rf"(?:SEA{_SEP})?WAY{_SEP}BILL(?:{_SEP}{_NO})?"
    rf"|BILL{_SEP}OF{_SEP}LADING{_SEP}{_NO}"
    rf"|(?:HOUSE|MASTER|H|M){_SEP}B{_SEP}L(?:{_SEP}{_NO})?"
    rf"|B{_SEP}/{_SEP}L(?:{_SEP}{_NO})?"
    rf"|B\.?{_SEP}L\.?{_SEP}{_NO}"
    rf"|BL{_SEP}{_NO}"
    rf"|SWB{_SEP}{_NO}"
    rf"|{_NO}(?:{_SEP}&{_SEP}DATE)?{_SEP}OF{_SEP}(?:B{_SEP}/{_SEP}L|BILL{_SEP}OF{_SEP}LADING)"
    rf"|선하{_SEP}증권(?:{_SEP}{_NO})?"
    rf"|비엘{_SEP}{_NO}"
    r")(?![A-Z0-9])",
    re.I,
)
INVOICE_LABEL = re.compile(
    r"(?<![A-Z0-9가-힣])(?:"
    rf"(?:COMMERCIAL{_SEP})?INVOICE{_SEP}{_NO}"
    rf"|INV\.?{_SEP}{_NO}"
    rf"|{_NO}(?:{_SEP}&{_SEP}DATE)?{_SEP}OF{_SEP}(?:COMMERCIAL{_SEP})?INVOICE"
    rf"|인보이스{_SEP}{_NO}|송장{_SEP}{_NO}"
    r")(?![A-Z0-9])",
    re.I,
)
# B/L이 아닌 다른 번호 표기(값을 B/L 후보에서 뺄 때만 쓴다)
OTHER_LABEL = re.compile(
    r"(?<![A-Z0-9가-힣])(?:"
    rf"P{_SEP}/?{_SEP}O{_SEP}{_NO}|PURCHASE{_SEP}ORDER(?:{_SEP}{_NO})?|ORDER{_SEP}{_NO}"
    rf"|CONTRACT{_SEP}{_NO}|L{_SEP}/{_SEP}C{_SEP}{_NO}|LC{_SEP}{_NO}|CREDIT{_SEP}{_NO}"
    rf"|SEAL{_SEP}{_NO}?|BOOKING{_SEP}{_NO}?|CONTAINER{_SEP}{_NO}?|CNTR{_SEP}{_NO}?"
    rf"|{_NO}{_SEP}&{_SEP}DATE{_SEP}OF{_SEP}P{_SEP}/?{_SEP}O|OFFER{_SEP}{_NO}"
    rf"|VAT(?:{_SEP}{_NO})?|TAX{_SEP}(?:ID|{_NO})|TEL|FAX|PHONE|MOBILE|ZIP(?:{_SEP}CODE)?|POST(?:AL)?{_SEP}CODE"
    rf"|CERTIFICATE{_SEP}{_NO}|VOY(?:AGE)?{_SEP}{_NO}|FLIGHT{_SEP}{_NO}"
    rf"|주문{_SEP}{_NO}|계약{_SEP}{_NO}|컨테이너{_SEP}{_NO}?|사업자{_SEP}(?:등록{_SEP})?{_NO}|전화|팩스|우편{_SEP}번호"
    r")(?![A-Z0-9])",
    re.I,
)
_TOKEN = re.compile(r"[A-Z0-9][A-Z0-9\-/]*[A-Z0-9]|[A-Z0-9]", re.I)
_DATE = re.compile(r"^(?:\d{8}|\d{4}[-/.]\d{1,2}[-/.]\d{1,2}|\d{1,2}[-/.]\d{1,2}[-/.]\d{2,4})$")
_CONTAINER = re.compile(r"^[A-Z]{3}[UJZ]\d{7}$")
_MIN = 6
_MAX = 25


def norm_no(value: object) -> str:
    """번호 비교용: 영문 대문자·숫자만."""
    return re.sub(r"[^A-Z0-9]", "", str(value or "").upper())


def is_container(value: str) -> bool:
    """ISO 6346 컨테이너 번호(영문 3 + U/J/Z + 숫자 7, 확인 숫자 맞음)인지. 확인 숫자가 틀리면 컨테이너로 보지 않는다
    (B/L 번호를 모양만으로 버리지 않기 위해)."""
    v = norm_no(value)
    if not _CONTAINER.match(v):
        return False
    vals = {c: n for c, n in zip("ABCDEFGHIJKLMNOPQRSTUVWXYZ", _LETTER_VALUES, strict=True)}
    total = sum((vals[c] if c.isalpha() else int(c)) * (2**i) for i, c in enumerate(v[:10]))
    return total % 11 % 10 == int(v[10])


# ISO 6346 글자 값(11의 배수 건너뜀)
_LETTER_VALUES = [
    10,
    12,
    13,
    14,
    15,
    16,
    17,
    18,
    19,
    20,
    21,
    23,
    24,
    25,
    26,
    27,
    28,
    29,
    30,
    31,
    32,
    34,
    35,
    36,
    37,
    38,
]


def id_value(raw: str) -> str:
    """번호 칸 값 하나 → 정규화한 번호. 영문·숫자 6~25자이고 숫자가 있으며 날짜·금액이 아니어야 한다. 아니면 ''."""
    s = raw.strip().strip(".,;:")
    if not s or _DATE.match(s) or re.fullmatch(r"[\d,]+\.\d{1,2}", s):
        return ""
    v = norm_no(s)
    if not (_MIN <= len(v) <= _MAX) or not any(c.isdigit() for c in v):
        return ""
    return v


def _first_id(text: str) -> str:
    """글자 앞에서 처음 나오는 번호. 'FGLGZ 2612016'처럼 영문 머리와 숫자가 띄어 쓰여도 한 번호로 본다."""
    toks = _TOKEN.findall(text.upper())
    for i, t in enumerate(toks):
        if t.isalpha() and 2 <= len(t) <= 6 and i + 1 < len(toks) and toks[i + 1].isdigit():
            got = id_value(t + toks[i + 1])
            if got:
                return got
        got = id_value(t)
        if got:
            return got
        if t.isalpha() and len(t) > 6:  # 다른 낱말이 먼저 나오면 이 표기의 값이 아니다
            return ""
    return ""


def _ids_in(text: str) -> list[str]:
    """글자 안 번호를 모두(앞에서부터). 영문 머리와 숫자가 띄어 쓰여도 한 번호('FGLGZ 2612016')."""
    toks = _TOKEN.findall(text.upper())
    out: list[str] = []
    skip = False
    for i, t in enumerate(toks):
        if skip:
            skip = False
            continue
        got = id_value(t)
        if t.isalpha() and 2 <= len(t) <= 6 and i + 1 < len(toks) and toks[i + 1].isdigit():
            joined = id_value(t + toks[i + 1])
            if joined:
                got, skip = joined, True
        if got and got not in out:
            out.append(got)
    return out


def _run_ids(text: str) -> list[str]:
    """표기 뒤 이어지는 번호들(한 칸에 인보이스 번호 여러 개 등). 다른 낱말·날짜가 나오면 멈춘다."""
    first = _first_id(text)
    if not first:
        return []
    out = [first]
    rest = text.upper().split(first[:4], 1)[-1] if first[:4] in text.upper() else ""
    for t in _TOKEN.findall(rest)[1:]:
        if _DATE.match(t) or (t.isalpha() and len(t) > 3):
            break
        got = id_value(t)
        if got and got not in out:
            out.append(got)
    return out


def _after_labels(label: re.Pattern[str], lines: list[str]) -> list[tuple[str, str]]:
    """표기 뒤 값: 같은 줄(표기 바로 뒤) → 다음 줄 첫 번호. → [(번호, 어디서)]"""
    out: list[tuple[str, str]] = []
    for i, ln in enumerate(lines):
        for m in label.finditer(ln):
            got = _first_id(ln[m.end() :])
            where = "같은 줄"
            if not got and i + 1 < len(lines):
                got, where = _first_id(lines[i + 1]), "다음 줄"
            if got and all(got != v for v, _ in out):
                out.append((got, where))
    return out


def _grid_labels(label: re.Pattern[str], grid: list[list[object]]) -> list[tuple[str, str]]:
    """표(엑셀 칸·PDF 표): 표기 칸의 같은 칸 뒤 → 오른쪽 칸 → 아래 칸."""
    out: list[tuple[str, str]] = []
    for r, row in enumerate(grid):
        for c, cell in enumerate(row):
            text = str(cell or "")
            m = label.search(text)
            if not m or len(text) > 80:
                continue
            got, where = _first_id(text[m.end() :]), "같은 칸"
            if not got:
                right = next((str(x) for x in row[c + 1 :] if x not in (None, "")), "")
                got, where = _first_id(right), "오른쪽 칸"
            if not got and r + 1 < len(grid) and c < len(grid[r + 1]):
                got, where = _first_id(str(grid[r + 1][c] or "")), "아래 칸"
            if got and all(got != v for v, _ in out):
                out.append((got, where))
    return out


def find_labeled(
    label: re.Pattern[str], lines: Iterable[str], grids: Iterable[list[list[object]]] = ()
) -> list[tuple[str, str]]:
    """표기(label) 뒤 번호들 → [(번호, 어디서)]. 줄 글자와 표 칸을 모두 본다(같은 번호는 한 번)."""
    out = _after_labels(label, [str(x) for x in lines])
    for g in grids:
        for v, where in _grid_labels(label, g):
            if all(v != x for x, _ in out):
                out.append((v, where))
    return out


def containers(text: str) -> list[str]:
    """글자 안 컨테이너 번호(확인 숫자 맞는 것만)."""
    out: list[str] = []
    for m in re.finditer(r"(?<![A-Z0-9])([A-Z]{3}[UJZ])\s?(\d{6})\s?(\d)(?![0-9])", text.upper()):
        v = "".join(m.groups())
        if is_container(v) and v not in out:
            out.append(v)
    return out


def _labeled_all(
    label: re.Pattern[str], lines: list[str], grids: list[list[list[object]]]
) -> list[str]:
    """표기 뒤 번호들(한 줄·한 칸에 이어 적힌 번호까지). 인보이스·다른 번호용."""
    out = [v for v, _ in find_labeled(label, lines, grids)]
    for ln in [*lines, *(str(c or "") for g in grids for row in g for c in row)]:
        for m in label.finditer(ln):
            out += _run_ids(ln[m.end() :])
    return list(dict.fromkeys(out))


_NUMERIC = re.compile(r"^[\d,]+(?:\.\d+)?$")


def _is_number_cell(cell: object) -> bool:
    if isinstance(cell, bool):
        return False
    if isinstance(cell, int | float):
        return True
    return isinstance(cell, str) and bool(_NUMERIC.match(cell.strip()))


def item_ids(grids: Iterable[list[list[object]]]) -> list[str]:
    """품목 줄(숫자 칸이 2개 이상인 줄)의 글자 칸 번호 = 모델·품번 쪽. 날짜·금액·숫자 칸은 보지 않는다."""
    out: list[str] = []
    for g in grids:
        for row in g:
            if sum(1 for c in row if _is_number_cell(c)) < 2:
                continue
            for c in row:
                if isinstance(c, str) and not _is_number_cell(c):
                    out += [v for v in _ids_in(c) if v not in out]
    return out


def read_numbers(
    lines: list[str],
    grids: list[list[list[object]]],
    models: Iterable[str] = (),
    ocr_lines: list[str] | None = None,
) -> dict:
    """서류 하나의 번호들 → {bl: [(번호, 어디서)], invoice, other, models, free: [(번호, 출처)]}.
    other = B/L이 아닌 것으로 확인된 번호(다른 번호 표기 값·컨테이너). models = 품목 표 모델명·품목 줄 번호(정규화).
    free = 표기 없이 본문에 적힌 번호(글자층, 글자층이 없으면 OCR) — 후보일 뿐 이것만으로 정하지 않는다.
    ocr_lines = 글자층과 따로 PC 안 OCR로 읽은 줄(글자층이 있는데 제목을 못 찾은 PDF). 표기 뒤 값은 '· OCR'을 붙인다."""
    ocr = list(ocr_lines or [])
    text = "\n".join([*lines, *ocr])
    bl = find_labeled(BL_LABEL, lines, grids)
    for v, where in find_labeled(BL_LABEL, ocr):
        if all(v != x for x, _ in bl):
            bl.append((v, f"{where} · OCR"))
    invoice = _labeled_all(INVOICE_LABEL, [*lines, *ocr], grids)
    other = _labeled_all(OTHER_LABEL, [*lines, *ocr], grids) + containers(text)
    items = item_ids(grids)
    labeled = {v for v, _ in bl} | set(invoice) | set(other)
    src, free_lines = ("글자층", lines) if any(x.strip() for x in lines) else ("OCR", ocr)
    free = [(v, src) for ln in free_lines for v in _ids_in(ln) if v not in labeled]
    return {
        "bl": bl,
        "invoice": invoice,
        "other": list(dict.fromkeys(other)),
        "models": [
            m for m in dict.fromkeys([*(norm_no(x) for x in models), *items]) if len(m) >= 4
        ],
        "free": list(dict.fromkeys(free)),
    }


# OCR이 자주 헷갈리는 글자(같은 무리끼리만 같다고 본다)
_CONFUSE = [set("O0DQ"), set("I1L"), set("Z2"), set("S5"), set("B8"), set("G6")]


def ocr_same(a: str, b: str, max_diff: int = 2) -> bool:
    """OCR로 읽은 번호(a)와 다른 근거의 번호(b)가 혼동 글자만 다른지(길이 8자 이상, 다른 글자 max_diff개까지).
    같으면 True. 자동 확정 근거가 아니라 다른 근거와 '대조'할 때만 쓴다."""
    a, b = norm_no(a), norm_no(b)
    if a == b:
        return True
    if len(a) != len(b) or len(a) < 8:
        return False
    diff = [(x, y) for x, y in zip(a, b, strict=True) if x != y]
    return len(diff) <= max_diff and all(any({x, y} <= g for g in _CONFUSE) for x, y in diff)


def folder_numbers(path: str) -> list[str]:
    """[폴더 선택] 경로의 '폴더' 이름에 적힌 번호(영문·숫자 6자 이상, 숫자 포함 — id_value와 같은 값 검사만). 파일 이름은
    보지 않는다(실제 서류에서 파일 이름의 번호가 인보이스 번호였음, 12/11). 이 번호만으로는 정하지 않는다."""
    out: list[str] = []
    for nums in folder_levels(path):
        out += [v for v in nums if v not in out]
    return out


def folder_levels(path: str) -> list[list[str]]:
    """폴더 이름의 번호를 가까운 폴더부터(파일 바로 위 → 상위). 상위 폴더 이름은 다른 선적 건 번호일 수 있어
    (실제: 'B/L1 …' 폴더 안에 'B/L2 …' 하위 폴더, 12/11) 가까운 폴더에서 맞는 번호가 있으면 그것만 쓴다."""
    segs = path.replace("\\", "/").split("/")[:-1]
    return [_ids_in(seg) for seg in reversed(segs)]


def excluded(value: str, others: set[str], models: set[str]) -> str:
    """B/L 후보가 다른 번호로 확인되면 그 이유, 아니면 ''. 모델명은 같거나 모델명의 일부(4자 이상)일 때."""
    if is_container(value):
        return "컨테이너 번호"
    if value in others:
        return "다른 번호(인보이스·주문·씰·부킹 등)"
    if any(value == m or (len(value) >= 4 and value in m) for m in models):
        return "모델명"
    return ""
