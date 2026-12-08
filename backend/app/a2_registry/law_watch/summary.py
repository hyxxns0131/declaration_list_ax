"""공전 개정 요약 — 알림 줄 [?]에 마우스를 올리면 보이는 글(HS 요청 12/08). 담당: KHS [재사용]

기존 SAMC 도구 law_data/law_watch.py의 card_text·MaterialMap을 옮겼다(AI 없음, 규칙만):
- 식품안전나라 I0940 '기구 및 용기포장 공전'(FOODSAFETY_API_KEY): 재질 분류별 시험항목·기준·근거 고시(SORC)
- 그 고시 번호가 근거인 줄 → 대상 재질. 우리가 다루는 재질(실적·수입신고서 재질)과 겹치면 '🚨 우리 취급 재질 관련'
- 주요 내용: 법제처 행정규칙 본문 API의 제·개정 이유 중 '주요내용'
재질 코드명 → 공전 재질 분류: 이름 끝이 분류 이름이면 그것(예: 고무제), 괄호 안 '…도장'이면 그 재질도
(금속제(불소수지도장) → 금속제 + 불소수지), 합성수지 계열 코드(D1…)는 합성수지제 공통 기준도.
기준 수치는 공전 API 값 그대로 보여 준다. 판단에 쓰지 않는다(참고). 최신본은 링크의 고시 본문으로 확인.
"""

import re

import httpx

from app.core.config import get_settings
from app.core.storage import public_db
from app.core.storage import work_db_more as store

CODEX_URL = "http://openapi.foodsafetykorea.go.kr/api/{key}/I0940/json/{start}/{end}"
REASON_URL = "https://www.law.go.kr/DRF/lawService.do"
CODEX_KEY = "law-watch:codex"
CODEX_HOURS = 12
REASON_KEY = "law-watch:reason:"


def fetch_codex() -> list[dict]:
    """공전 기준 전체(400여 줄, 12시간 캐시). 키가 없거나 실패하면 []."""
    got = store.cache_get(CODEX_KEY, max_age_hours=CODEX_HOURS)
    if isinstance(got, list) and got:
        return got
    key = get_settings().foodsafety_api_key
    if not key:
        return []
    rows: list[dict] = []
    start = 1
    try:
        while True:
            r = httpx.get(CODEX_URL.format(key=key, start=start, end=start + 999), timeout=60)
            d = r.json().get("I0940", {})
            if (d.get("RESULT") or {}).get("CODE") not in ("INFO-000", None):
                return []
            rows += d.get("row") or []
            if start + 999 >= int(d.get("total_count") or 0):
                break
            start += 1000
    except (httpx.HTTPError, ValueError):
        return []
    store.cache_put(CODEX_KEY, rows)
    return rows


def reason_main(seq: str) -> str:
    """법제처 제·개정 이유 중 '주요내용'(없으면 개정 이유) 한 문단. 실패하면 ''."""
    got = store.cache_get(REASON_KEY + seq)
    if isinstance(got, str):
        return got
    oc = get_settings().law_api_oc
    if not oc:
        return ""
    try:
        d = httpx.get(
            REASON_URL, params={"OC": oc, "target": "admrul", "ID": seq, "type": "JSON"}, timeout=30
        ).json()
    except (httpx.HTTPError, ValueError):
        return ""
    text = main_text(((d.get("AdmRulService") or {}).get("제개정이유") or {}).get("제개정이유내용"))
    store.cache_put(REASON_KEY + seq, text)
    return text


def main_text(raw: object) -> str:
    """제개정이유내용([[줄…]]) → '주요내용' 부분을 한 문단으로. 순수 함수."""
    lines: list[str] = []

    def flat(x: object) -> None:
        if isinstance(x, list):
            for y in x:
                flat(y)
        elif isinstance(x, str):
            lines.append(x.strip())

    flat(raw)
    lines = [x for x in lines if x]
    cut = next((i for i, x in enumerate(lines) if "주요" in x and x.startswith("◇")), None)
    body = lines[cut + 1 :] if cut is not None else [x for x in lines if not x.startswith("◇")]
    return re.sub(r"\s+", " ", " ".join(body)).strip()


# ── 재질 코드명 → 공전 재질 분류 ──
def _codes() -> dict[str, str]:
    try:
        rows = public_db.select_public("material_codes", {"select": "name,code"})
    except Exception:  # noqa: BLE001 — 못 읽어도 이름으로만 맞춘다
        return {}
    return {(r.get("name") or "").strip(): r.get("code") or "" for r in rows}


def categories(material: str, cats: set[str], codes: dict[str, str]) -> list[str]:
    """재질 코드명 1개 → 공전 재질 분류들. 순수 함수(기존 도구 MaterialMap.categories 간단판)."""
    material = material.strip()
    m = re.match(r"^(.+?)\((.+)\)$", material)
    base, inner = (m.group(1).strip(), m.group(2)) if m else (material, "")
    parts = [material] if material in cats else [base]
    if re.search(r"(도장|도금)$", inner):
        parts.append(re.sub(r"(도장|도금)$", "", inner.split(",")[0].strip()))
    out: list[str] = []
    for p in parts:
        if p in cats:
            hit = [p]
        else:
            ends = [c for c in cats if p.endswith(c)]
            hit = [max(ends, key=len)] if ends else []
        out += [h for h in hit if h not in out]
    code = codes.get(material) or codes.get(base) or ""
    if code.startswith("D1") and "합성수지제" in cats and "합성수지제" not in out:
        out.append("합성수지제")
    return out


def our_materials() -> list[str]:
    """우리가 다루는 재질: 모든 화주 실적 재질 + 수입신고서(제품) 재질."""
    from app.a2_registry.products import service as products

    names: list[str] = []
    sids: set[str] = set()
    for rec, sid in store.list_records():
        names += rec.materials
        sids.add(sid)
    for sid in sids:
        for p in products.products_for(sid):
            names += p.get("materials") or []
    return list(dict.fromkeys(n.strip() for n in names if n and n.strip()))


# ── 기준 문구 ──
def _spec_text(r: dict) -> str:
    """'0.01이하' + 'mg/kg' (+ 조건 '(영·유아용 고무제에 한함)') → '0.01 mg/kg 이하(영·유아용 고무제에 한함)'."""
    s = " ".join((r.get("SPEC_VAL_SUMUP") or "").split())
    if s and len(s) <= 60:
        return s
    v = (r.get("SPEC_VAL") or "").strip()
    m = re.match(r"^([\d.,]+)\s*(.*)$", v)
    txt = (
        f"{m.group(1)} {r.get('UNIT_NM') or ''} {m.group(2)}".strip()
        if m
        else f"{v} {r.get('UNIT_NM') or ''}"
    )
    tail = re.findall(r"\(([^()]*(?:한함|단,)[^()]*)\)", s)
    return re.sub(r"\s+", " ", txt + (f"({tail[-1]})" if tail else "")).strip()


def item_lines(rows: list[dict]) -> list[str]:
    """한 재질 분류의 기준 줄들 → ['납: (용출규격)1 이하 / (잔류규격)100 이하(…)', …]. 세부 항목(FNPRT)은 묶는다."""
    by: dict[str, list[str]] = {}
    for r in rows:
        name = (r.get("T_KOR_NM") or "").strip()
        if not name or (r.get("FNPRT_ITM_NM") or "").strip():
            continue
        t = _spec_text(r)
        if t and t not in by.setdefault(name, []):
            by[name].append(t)
    return [f"{n}: {' / '.join(sorted(v))}" for n, v in sorted(by.items())]


def card(
    no: str, effective: str, codex: list[dict], ours: list[str], codes: dict[str, str], main: str
) -> dict:
    """한 고시(제{no}호) 요약. 순수 함수(입력만 씀)."""
    tag = f"제{no}호"
    rows = [r for r in codex if tag in (r.get("SORC") or "").replace(" ", "")]
    cats_all = {r.get("PC_KOR_NM") or "" for r in codex}
    cats = sorted({r.get("PC_KOR_NM") or "" for r in rows} - {""})
    mine: dict[str, list[str]] = {}
    for m in ours:
        for c in categories(m, cats_all, codes):
            if c in cats:
                mine.setdefault(c, []).append(m)
    hit = sorted(mine)
    show = hit or cats
    return {
        "related": bool(hit),
        "head": f"{'🚨 우리 취급 재질 관련' if hit else 'ℹ️ 참고'} | 시행 {effective}",
        "target": f"대상 재질: {', '.join(cats) or '공전 API에 아직 없음(확인 필요)'}",
        "ours": ", ".join(dict.fromkeys(x for c in hit for x in mine[c])),
        "items": [
            {"category": c, "lines": item_lines([r for r in rows if r.get("PC_KOR_NM") == c])}
            for c in show
        ],
        "main": main,
    }


def summary(rev: dict) -> dict:
    """알림 한 줄(rev: seq·no·effective) → card + 출처. 실패해도 빈 칸으로 돌려준다."""
    out = card(
        rev.get("no", ""),
        rev.get("effective", ""),
        fetch_codex(),
        our_materials(),
        _codes(),
        reason_main(rev.get("seq", "")),
    )
    out["source"] = "식품안전나라 기구 및 용기포장 공전(I0940) · 법제처 제·개정 이유"
    return out
