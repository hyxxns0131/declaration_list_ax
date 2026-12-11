"""칸 격자 → 머리 칸(B/L·모선·통화 …) + 품목 줄. 순수 함수. 담당: KHS [개선] A0-1

엑셀이든 글자 PDF든 같은 규칙으로 읽는다.
- 머리 칸: '라벨' 칸 오른쪽(또는 같은 칸 ':' 뒤)의 값
- 품목 표: 머리글 줄(모델·품명·카톤 …)을 찾아 그 아래를 TOTAL 줄이나 빈 줄까지
라벨·머리글 단어는 아래 표에만 둔다. 서류 양식이 새로 나오면 단어만 추가한다.
"""

import re
from datetime import date, datetime

from pydantic import BaseModel
from pydantic import Field as PField

from app.core.schema.document import DocumentLine

Grid = list[list[object]]


def norm(text: object) -> str:
    return re.sub(r"[^0-9a-z가-힣]", "", str(text or "").lower())


# 머리 칸: (칸 이름, 라벨 후보). 긴 라벨을 먼저 본다(producer address > producer).
HEAD_LABELS: list[tuple[str, tuple[str, ...]]] = [
    (
        "manufacturer_address",
        ("produceraddress", "manufactureraddress", "생산자주소", "제조사주소"),
    ),
    ("manufacturer_name", ("producer", "manufacturer", "생산자", "제조사")),
    ("bl_no", ("blno", "blnumber", "billofladingno", "선하증권번호")),
    ("invoice_no", ("invoiceno", "invno", "인보이스번호")),
    ("vessel", ("vesselvoyage", "oceanvessel", "vessel", "모선명", "선명")),
    ("on_board_date", ("shippedonboarddate", "onboarddate", "선적일")),
    ("doc_date", ("invoicedate", "date", "일자")),
    ("currency", ("currency", "통화")),
    ("total_cartons", ("numberofpackages", "noofpackages", "totalpackages", "총포장수")),
    ("total_gross_kg", ("grossweightkg", "grossweight", "총중량")),
]

# 품목 표 머리글: (칸 이름, 머리글 후보). qty_per_carton을 cartons보다 먼저 본다.
LINE_HEADERS: list[tuple[str, tuple[str, ...]]] = [
    ("model", ("model", "modelno", "itemno", "style", "모델")),
    ("description", ("description", "descriptionofgoods", "commodity", "품명")),
    ("qty_per_carton", ("qtyctn", "pcsctn", "qtycarton", "unitsctn", "카톤당", "입수")),
    ("quantity", ("quantity", "qty", "pcs", "totalqty", "수량")),  # 전체 개수(PCS 합계)
    ("cartons", ("ctns", "ctn", "cartons", "카톤")),
    ("net_kg", ("nw", "netweight", "순중량")),
    ("gross_kg", ("gw", "grossweight", "총중량")),
    ("amount", ("amount", "총액", "금액")),
    ("outer_color", ("outercolor", "외색")),
    ("color", ("innercolor", "color", "내색", "색상")),
]

PART_WORDS = ("sparepart", "spare", "parts", "부품", "부분품")
CURRENCY_RE = re.compile(r"\b(USD|CNY|RMB|JPY|EUR|KRW|HKD|VND|THB)\b", re.I)


class GridResult(BaseModel):
    head: dict[str, str] = PField(default_factory=dict)
    lines: list[DocumentLine] = PField(default_factory=list)
    totals: dict[str, float] = PField(default_factory=dict)  # TOTAL 줄
    header_found: bool = False
    head_text: str = ""  # 서류 종류 판별용 첫머리 글자


def to_float(v: object) -> float | None:
    if v is None:
        return None
    if isinstance(v, int | float):
        # 엑셀 수식 칸(단가 × 수량)의 저장값은 소수 찌꺼기가 붙는다: 261.65 × 900 = 235484.99999999997
        # → 소수 6자리에서 정리(화면·엑셀 표시값 235,485.00과 같게, 12/11 SAMC 회의 S열)
        return round(float(v), 6)
    s = re.sub(r"[^0-9.\-]", "", str(v))
    try:
        return float(s) if s not in ("", "-", ".") else None
    except ValueError:
        return None


def to_date_text(v: object) -> str:
    if isinstance(v, datetime | date):
        return v.strftime("%Y-%m-%d")
    s = str(v or "").strip()
    m = re.search(r"(\d{4})[.\-/](\d{1,2})[.\-/](\d{1,2})", s)
    return f"{m[1]}-{int(m[2]):02d}-{int(m[3]):02d}" if m else s


_MONTHS = {m: i for i, m in enumerate(
    ("JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"), start=1
)}  # fmt: skip
_YMD = re.compile(r"(\d{4})[.\-/](\d{1,2})[.\-/](\d{1,2})")
_DMY = re.compile(r"(?<!\d)(\d{1,2})[.\-/](\d{1,2})[.\-/](\d{4})(?!\d)")
_D_MON_Y = re.compile(r"(?<!\d)(\d{1,2})[\s\-.,]*([A-Z]{3})[A-Z]*[\s\-.,]*(\d{4})", re.I)
_MON_D_Y = re.compile(r"\b([A-Z]{3})[A-Z]*[\s\-.]*(\d{1,2})(?:ST|ND|RD|TH)?[\s,.\-]*(\d{4})", re.I)


def date_only(v: object) -> tuple[str, bool]:
    """글에서 날짜만 꺼내 YYYY-MM-DD로(12/01: B/L 선적일에 'Klong Ton Nua, Bangkok ON: 05/11/2026'처럼 주소가 섞여 들어옴).
    (날짜, 일·월 순서를 추정했는지). 날짜가 없으면 ("", False).
    05/11/2026처럼 일·월을 가를 수 없으면 일/월(DD/MM) 순서로 본다 — 선적서류(B/L 등)의 국제 표기. 추정했다는 표시를 남긴다."""
    if isinstance(v, datetime | date):
        return v.strftime("%Y-%m-%d"), False
    s = str(v or "").strip()
    if not s:
        return "", False
    # 'ON:' 'ON BOARD' 뒤에 날짜가 있으면 그 부분을 먼저 본다
    m_on = re.search(
        r"(?:ON\s*BOARD(?:\s*DATE)?|SHIPPED\s*ON\s*BOARD|\bON)\s*[:：]?\s*(.+)$", s, re.I
    )
    for text in ([m_on.group(1)] if m_on else []) + [s]:
        m = _YMD.search(text)
        if m:
            return f"{m[1]}-{int(m[2]):02d}-{int(m[3]):02d}", False
        m = _DMY.search(text)
        if m:
            a, b, y = int(m[1]), int(m[2]), m[3]
            if a > 12 and b <= 12:
                return f"{y}-{b:02d}-{a:02d}", False
            if b > 12 and a <= 12:
                return f"{y}-{a:02d}-{b:02d}", False
            if a <= 12 and b <= 12:
                return f"{y}-{b:02d}-{a:02d}", a != b  # 일/월로 추정
        m = _D_MON_Y.search(text)
        if m and m[2].upper()[:3] in _MONTHS:
            return f"{m[3]}-{_MONTHS[m[2].upper()[:3]]:02d}-{int(m[1]):02d}", False
        m = _MON_D_Y.search(text)
        if m and m[1].upper()[:3] in _MONTHS:
            return f"{m[3]}-{_MONTHS[m[1].upper()[:3]]:02d}-{int(m[2]):02d}", False
    return "", False


def _match(cell_norm: str, keys: tuple[str, ...]) -> bool:
    return any(cell_norm == k or cell_norm.startswith(k) for k in keys)


# 값 자리에 다른 라벨이 붙어 있는 경우(B/L 머리 줄 "Vessel & Voyage: Port of loading: Sailing Date:")를
# 값으로 읽지 않으려고 쓰는 라벨 낱말 (HS 요청 11/26: 모선명에 라벨 글자가 들어간 문제)
_LABEL_WORDS = (
    "portofloading",
    "portofdischarge",
    "placeofreceipt",
    "placeofdelivery",
    "finaldestination",
    "sailingdate",
    "onboarddate",
    "voyageno",
    "vesselvoyage",
    "vessel",
    "shipper",
    "consignee",
    "notifyparty",
    "blno",
)


def looks_like_label(value: object) -> bool:
    """값이 아니라 라벨처럼 보이면 True: 'A: B: C:'처럼 라벨만 이어지거나 라벨 낱말로 시작하고 숫자가 없을 때."""
    if isinstance(value, datetime | date):
        return False
    s = str(value or "").strip()
    if not s:
        return True
    if re.fullmatch(r"(?:[^:]{1,40}:\s*)+", s):
        return True
    n = norm(s)
    return not re.search(r"\d", s) and any(n.startswith(w) for w in _LABEL_WORDS)


def _first_line(value: object) -> str:
    """여러 줄 칸(PDF 표)은 첫 줄만 값으로 본다."""
    return next((ln.strip() for ln in str(value).splitlines() if ln.strip()), "")


def _value_right(row: list[object], i: int) -> str:
    cell = str(row[i] or "")
    if ":" in cell and cell.split(":", 1)[1].strip():
        v = _first_line(cell.split(":", 1)[1])
        return "" if looks_like_label(v) else v
    for c in row[i + 1 :]:
        if c is not None and str(c).strip():
            if isinstance(c, datetime | date):
                return c  # type: ignore[return-value]
            v = _first_line(c)
            # 바로 옆(또는 그 첫 줄)이 다른 라벨이면 값이 없는 것 → 비워 두고 '확인 필요'
            return "" if looks_like_label(v) else v
    return ""


_CARTONS_IN = re.compile(r"(\d[\d,]*)\s*(?:CARTONS?|CTNS?|C/T|BOXES)\b", re.I)


def _cartons_in_row(row: list[object], i: int) -> str:
    """'Number of Packages | 14 | PALLETS. (999 CARTONS.)' 처럼 팔레트 수와 카톤 수가 같이 있으면 카톤 수.
    B/L·검역이력은 카톤 수로 세므로 단위를 맞춘다(11/30 B사 실제 서류: 14 팔레트 = 999 카톤)."""
    text = " ".join(str(c) for c in row[i:] if c not in (None, ""))
    m = _CARTONS_IN.search(text)
    return m.group(1).replace(",", "") if m else ""


def _parse_head(grid: Grid) -> dict[str, str]:
    head: dict[str, str] = {}
    for row in grid:
        for i, cell in enumerate(row):
            n = norm(str(cell or "").split(":")[0])
            if not n or len(n) > 30:
                continue
            for name, keys in HEAD_LABELS:
                if name not in head and _match(n, keys):
                    v = _value_right(row, i)
                    if name == "total_cartons":
                        v = _cartons_in_row(row, i) or v
                    if v:
                        head[name] = to_date_text(v) if "date" in name else str(v)
                    break
    return head


def _find_header(grid: Grid) -> tuple[int, dict[str, int]] | None:
    for r, row in enumerate(grid):
        cols: dict[str, int] = {}
        for c, cell in enumerate(row):
            n = norm(cell)
            if not n:
                continue
            for name, keys in LINE_HEADERS:
                if name not in cols and _match(n, keys):
                    cols[name] = c
                    break
        if len(cols) >= 3 and ("model" in cols or "description" in cols):
            return r, cols
    return None


def _cell(row: list[object], cols: dict[str, int], name: str) -> object:
    i = cols.get(name)
    return row[i] if i is not None and i < len(row) else None


def parse_grid(grid: Grid) -> GridResult:
    found = _find_header(grid)
    res = GridResult(head_text=" ".join(str(c) for row in grid[:5] for c in row if c))
    if not found:
        res.head = _parse_head(grid)
        return res
    hr, cols = found
    res.header_found = True
    end = len(grid)
    for r in range(hr + 1, len(grid)):
        row = grid[r]
        texts = [norm(c) for c in row]
        if not any(texts):
            if res.lines:
                end = r
                break
            continue
        if any(t.startswith(("total", "합계", "sum")) for t in texts):
            end = r + 1
            for name in ("cartons", "net_kg", "gross_kg", "amount"):
                v = to_float(_cell(row, cols, name))
                if v is not None:
                    res.totals[name] = v
            break
        model = str(_cell(row, cols, "model") or "").strip()
        desc = str(_cell(row, cols, "description") or "").strip()
        if not model and not desc:
            continue
        res.lines.append(
            DocumentLine(
                model=model,
                description=desc,
                qty_per_carton=to_float(_cell(row, cols, "qty_per_carton")),
                quantity=to_float(_cell(row, cols, "quantity")),
                cartons=to_float(_cell(row, cols, "cartons")),
                net_kg=to_float(_cell(row, cols, "net_kg")),
                amount=to_float(_cell(row, cols, "amount")),
                is_part=any(w in norm(desc) for w in PART_WORDS),
                color=str(_cell(row, cols, "color") or "").strip(),
                outer_color=str(_cell(row, cols, "outer_color") or "").strip(),
            )
        )
    # 통화: 머리 칸에 없으면 금액 머리글(Amount (USD))에서
    if "currency" not in res.head and "amount" in cols:
        m = CURRENCY_RE.search(str(grid[hr][cols["amount"]] or ""))
        if m:
            res.head["currency"] = m[1].upper()
    # 머리 칸은 품목 표 밖(위·아래)에서만 찾는다
    res.head = {**_parse_head(grid[end:]), **_parse_head(grid[:hr]), **res.head}
    return res


_CO_BOX1 = re.compile(r"goods\s+consigned\s+from", re.I)
_CO_BOX2 = re.compile(r"(^|\s)2\s*[.,]?\s*goods\s+consigned\s+t", re.I)
_CO_PRODUCER = re.compile(r"producer|manufacturer", re.I)
_CO_NOISE = re.compile(r"\b(TEL|FAX|TAX\s*ID|E-?MAIL)\b.*$", re.I)


def co_exporter(lines: list[str]) -> tuple[str, str]:
    """원산지증명서 글자 줄 → (이름, 주소). 생산자(Producer·Manufacturer) 칸이 없는 양식(FORM AK·E 등)에서
    1번 칸 'Goods consigned from (Exporter...)' 바로 아래 첫 줄 = 이름, 2번 칸 전까지 = 주소(전화·팩스·세금번호 뺌).
    생산자 칸이 있는 양식이거나 1번 칸을 못 찾으면 ("", ""). 2번 칸(수하인)은 쓰지 않는다(12/01 B사)."""
    texts = [str(x or "").strip() for x in lines]
    if any(_CO_PRODUCER.search(t) for t in texts):
        return "", ""
    start = next((i for i, t in enumerate(texts) if _CO_BOX1.search(t)), None)
    if start is None:
        return "", ""
    body: list[str] = []
    for t in texts[start + 1 :]:
        if _CO_BOX2.search(t) or re.match(r"^\s*2\s*[.,]", t):
            break
        if t:
            body.append(t)
        if len(body) >= 5:
            break
    if not body:
        return "", ""
    name = body[0]
    addr = " ".join(_CO_NOISE.sub("", t).strip(" ,") for t in body[1:])
    addr = re.sub(r"\s+", " ", addr).strip(" ,")
    return name, addr
