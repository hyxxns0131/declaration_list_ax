"""재질 구분표를 법령자료(공전 원문)에서 읽기. 담당: LSY [신규] (12/04 LSY: 하드코딩하지 말고 법령에서)

출처: Supabase law_documents(PM이 올린 법령자료, 공개 표 — core/storage/public_db 읽기만) 중 '공전 원문'.
본문의 「Ⅴ. 재질별 규격 › 7. 유리제, 도자기제, 법랑 및 옹기류」 구분 표(가. 유리제 / 나. 도자기제·옹기류 / 다. 법랑)를
조건 표(tables.py 형식: {재질: [{label, depth_min_cm, depth_max_cm, volume_min_ml, volume_max_ml, heat, flat}]})로 바꾼다.
고시가 개정돼 법령자료가 바뀌면 그대로 따라간다. 화주 설정 spec_class_table이 있으면 그것이 먼저다.
표 글자는 '|'로 칸이 나뉘고(합친 칸은 아래 행에서 생략됨), 수치 칸(mg/L·㎍/㎠ 이하)이 나오면 한 행이 끝난다.
"""

import re

from app.a3_judge.spec_class.family import FAMILIES

SOURCE = "공전 원문(법령자료) 재질별 규격 구분 표"
_SECTION = re.compile(r"([가-하])\.\s*(유리제|도자기제\s*[·ㆍ.,]\s*옹기류|법랑)\s*\|")
_DEPTH = re.compile(r"깊이가?\s*([\d.]+)\s*(cm|mm)\s*(이상|미만)")
_VOL = re.compile(r"([\d.]+)\s*(mL|ml|L|ℓ)\s*(이상|미만|이하|초과)")
_VALUE = re.compile(r"(mg|㎍|μg|µg)\s*/|^[\d.]+$")  # 수치 칸(단위 있음, 또는 숫자만)
_HEADER = {"구분", "납", "카드뮴", "비소", "안티몬"}


_AREA = re.compile(r"(㎍|μg|µg|ug|mg)\s*/\s*(㎠|cm2|cm²|㎡|dm2|dm²|cm)", re.I)
_PER_L = re.compile(r"(mg|㎍|μg|µg|ug)\s*/\s*(L|ℓ|ml|mL|㎖)\b", re.I)


def unit_kind(text: str) -> str:
    """기준 단위 글자 → 'area'(면적당, 예: ㎍/㎠) · 'volume'(용량당, 예: mg/L) · ''."""
    t = text or ""
    if _AREA.search(t):
        return "area"
    if _PER_L.search(t):
        return "volume"
    return ""


def _ml_txt(v: float) -> str:
    return f"{v / 1000:g}L" if v >= 1000 else f"{v:g}mL"


def _cond_text(r: dict) -> str:
    """표 행 → '깊이 2.5cm 이상, 용량 600mL 이상 3L 미만'(RULES 11-5 적는 법에 맞춤)."""
    out = []
    if r.get("depth_max_cm") is not None:
        out.append(f"깊이 {r['depth_max_cm']:g}cm 미만")
    elif r.get("depth_min_cm") is not None:
        out.append(f"깊이 {r['depth_min_cm']:g}cm 이상")
    lo, hi = r.get("volume_min_ml"), r.get("volume_max_ml")
    if lo is not None and hi is not None:
        out.append(f"용량 {_ml_txt(lo)} 이상 {_ml_txt(hi)} 미만")
    elif lo is not None:
        out.append(f"용량 {_ml_txt(lo)} 이상")
    elif hi is not None:
        out.append(f"용량 {_ml_txt(hi)} 미만")
    return ", ".join(out)


def spec_for_test(
    family: str, kind: str, table: dict, heat: bool | None = None, limits: dict | None = None
) -> str:
    """성적서 기준 단위(+ 기준 수치)와 같은 공전 표 행의 구분 글자(12/07 LSY).
    수치가 있으면 수치까지 같은 행만 → 용량 구간까지. 행이 갈리면 공통인 깊이만, 그것도 갈리면 ''."""
    rows = [
        r
        for r in table.get(family) or []
        if isinstance(r, dict) and r.get("unit") == kind and not r.get("flat")
    ]
    if heat is not None:
        rows = [r for r in rows if r.get("heat") in (None, heat)] or rows
    if limits:
        hit = [
            r
            for r in rows
            if (common := set(limits) & set(r.get("limits") or {}))
            and all(abs(float(limits[k]) - r["limits"][k]) < 1e-9 for k in common)
        ]
        if len({_cond_text(r) for r in hit}) == 1:
            return _cond_text(hit[0])
        rows = hit or rows
    return depth_for_unit(family, kind, {family: rows}, None)


def depth_for_unit(family: str, kind: str, table: dict, heat: bool | None = None) -> str:
    """공전 표에서 이 단위(면적당/용량당)를 쓰는 행들의 깊이 조건이 하나로 모이면 '깊이 2.5cm 미만' 같은 글자(12/07 LSY).
    수치는 표에서 읽는다(하드코딩 없음). 표에 단위가 없거나 조건이 갈리면 ''."""
    rows = [
        r
        for r in table.get(family) or []
        if isinstance(r, dict) and r.get("unit") == kind and not r.get("flat")
    ]
    if heat is not None:
        rows = [r for r in rows if r.get("heat") in (None, heat)] or rows
    conds = set()
    for r in rows:
        if r.get("depth_max_cm") is not None:
            conds.add(f"깊이 {r['depth_max_cm']:g}cm 미만")
        elif r.get("depth_min_cm") is not None:
            conds.add(f"깊이 {r['depth_min_cm']:g}cm 이상")
        else:
            return ""
    return conds.pop() if len(conds) == 1 else ""


def _ml(num: str, unit: str) -> float:
    v = float(num)
    return v * 1000 if unit in ("L", "ℓ") else v


def _families(head: str) -> list[str]:
    return [f for f in FAMILIES if f in head]


def _rows(cells: list[str]) -> list[dict]:
    """한 재질 표의 칸들 → 조건 행 목록. 상태: 깊이 → 가열조리용 → 용량 순서로 위 칸이 바뀌면 아래 조건을 지운다."""
    out: list[dict] = []
    depth: dict = {}
    heat: dict = {}
    vol: dict = {}
    labels: dict[str, str] = {}
    flat_alt = False
    in_values = False
    items: list[str] = []  # 머리 칸 순서(납·카드뮴 …) — 수치 칸을 항목에 맞춘다(12/07)
    cur: list[dict] = []  # 지금 수치를 받는 행
    vi = 0
    for c in cells:
        cc = c.replace(" ", "")
        if not cc:
            continue
        if cc in _HEADER:
            if cc != "구분" and cc not in items:
                items.append(cc)
            continue
        if _VALUE.search(c):
            if not in_values:
                cur, vi = [], 0
            if not in_values and (depth or heat or vol or flat_alt):
                label = " · ".join(v for k, v in labels.items() if v)
                unit = {"unit": k} if (k := unit_kind(c)) else {}
                base = {**depth, **heat, **vol, "label": label, **unit}
                new = (
                    [{"flat": True, "label": label, **unit}] if flat_alt else []
                )  # 채울 수 없거나 얕음 → 평판 행 먼저
                for r in [*new, base]:
                    if r not in out:
                        out.append(r)
                        cur.append(r)
            # 수치 칸 = 머리 칸 순서(납 → 카드뮴 …)의 기준값. 성적서 기준과 맞춰 구분을 거꾸로 찾는 데 쓴다(12/07)
            if num := re.match(r"\s*([\d.]+)", c):
                item = items[vi] if vi < len(items) else f"항목{vi + 1}"
                for r in cur:
                    r.setdefault("limits", {})[item] = float(num.group(1))
                vi += 1
            in_values = True
            continue
        in_values = False
        changed = False
        if m := _DEPTH.search(c):
            v = float(m.group(1)) / (10 if m.group(2) == "mm" else 1)
            depth = {"depth_min_cm": v} if m.group(3) == "이상" else {"depth_max_cm": v}
            flat_alt = "채울수없" in cc
            heat, vol = {}, {}
            labels = {"depth": c.strip(), "heat": "", "vol": ""}
            changed = True
        if "가열조리용" in cc:
            heat = {"heat": "이외" not in cc}
            vol = {}
            labels["heat"], labels["vol"] = c.strip() if not changed else "", ""
            changed = True
        if "용량" in cc:
            vol = {}
            for num, unit, op in _VOL.findall(c):
                key = "volume_min_ml" if op in ("이상", "초과") else "volume_max_ml"
                vol[key] = _ml(num, unit)
            if not changed:
                labels["vol"] = c.strip()
    return out


def parse_law_table(text: str) -> dict:
    """공전 본문 글자 → {재질: [조건 행]}(순수 함수). 못 찾으면 {}."""
    found: dict[str, list[dict]] = {}
    marks = list(_SECTION.finditer(text or ""))
    for i, m in enumerate(marks):
        fams = _families(m.group(2))
        if not fams or any(f in found for f in fams):
            continue  # 같은 표가 본문에 또 나오면 처음 것만
        end = marks[i + 1].start() if i + 1 < len(marks) else min(len(text), m.end() + 3000)
        chunk = text[m.end() : end]
        nxt = re.search(r"\|\s*\d+\.\s", chunk)  # 다음 재질 번호(8. 전분제 등)에서 끊음
        cells = [c.strip() for c in (chunk[: nxt.start()] if nxt else chunk).split("|")]
        rows = _rows(cells)
        if rows:
            for f in fams:
                found[f] = rows
    return found


_NOTICE = re.compile(r"제\s*(\d{4})\s*[-–]\s*(\d+)\s*호")


def source_label(body: str, doc: dict) -> str:
    """근거에 보일 기준 이름: 본문의 고시 번호(예: 제2026-72호)가 있으면 그것, 없으면 법령자료 번호·제목(12/07).
    구분 표 바로 앞 고시 번호를 먼저 찾고, 없으면 본문 처음 것."""
    at = _SECTION.search(body)
    before = body[: at.start()] if at else ""
    hits = list(_NOTICE.finditer(before)) or list(_NOTICE.finditer(body))
    if hits:
        m = hits[-1] if before and _NOTICE.search(before) else hits[0]
        return f"공전 구분 표(제{m.group(1)}-{m.group(2)}호)"
    return f"{SOURCE} — {doc.get('doc_no') or ''} {doc.get('title') or ''}".strip()


_CACHE: dict[str, dict] = {}


def law_spec_table() -> dict:
    """법령자료에서 읽은 구분표(한 번 읽으면 기억). 못 읽으면 {} → 지금처럼 입력값만 정리."""
    if "t" in _CACHE:
        return _CACHE["t"]
    table: dict = {}
    try:
        from app.core.storage.public_db import select_public

        docs = select_public("law_documents", {"select": "doc_no,title,body"}, limit=50)
        for d in sorted(docs, key=lambda d: str(d.get("doc_no") or "")):
            if "공전" in str(d.get("title") or ""):
                table = parse_law_table(str(d.get("body") or ""))
                if table:
                    table["_source"] = source_label(str(d.get("body") or ""), d)  # type: ignore[assignment]
                    break
    except Exception:  # noqa: BLE001 — 법령자료를 못 읽어도 판단은 계속(입력값만 정리)
        table = {}
    _CACHE["t"] = table
    return table


def spec_options(table: dict) -> list[dict]:
    """드롭다운 목록(12/07 LSY, JUJ 기업 설정 '실적별 재질 구분 고정'용). 공전 표 행마다
    {family, value(칸에 넣을 글자), label(공전 원문 구분), unit}. 수치는 표에서 읽음(하드코딩 없음).
    값은 parse_spec으로 다시 읽혀 비교된다(이상·미만·용량 구간)."""
    out: list[dict] = []
    seen: set[tuple[str, str]] = set()
    for fam, rows in table.items():
        if fam.startswith("_") or not isinstance(rows, list):
            continue
        for r in rows:
            if not isinstance(r, dict):
                continue
            parts = ["평판(액체 못 채움)"] if r.get("flat") else []
            cond = "" if r.get("flat") else _cond_text(r)
            if cond:
                parts.append(cond)
            if r.get("heat") is True:
                parts.append("가열조리용")
            elif r.get("heat") is False:
                parts.append("가열조리용 이외")
            value = ", ".join(parts)
            if not value or (fam, value) in seen:
                continue
            seen.add((fam, value))
            out.append(
                {
                    "family": fam,
                    "value": value,
                    "label": r.get("label") or "",
                    "unit": r.get("unit") or "",
                }
            )
    return out
