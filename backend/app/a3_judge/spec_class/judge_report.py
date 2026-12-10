"""시험성적서 → 재질 구분 판정(12/08 LSY, 담당자와 정한 판정 그림 그대로). 순수 함수, AI 없음. 담당: LSY [신규]

재질 구분만 법령(공전 구분 표)이 먼저다. 화주 설정·예전 이력은 값을 바꾸지 않고 메모로만 남긴다(12/08 담당자 결정).

  0. 성적서 속 재질(검체)마다 따로 진행 — 유리와 도자기가 같이 있으면 각각
  1. 가려야 하는 재질인가? 유리·도자기·옹기·법랑만 → 아니면 '건너뜀'
  2. 기준 숫자가 다 있나? 그 재질 공전 표에 있는 항목(유리: 납·카드뮴 / 도자기·옹기: +비소 / 법랑: +안티몬)
     — 항목 목록도 공전 표에서 읽는다(하드코딩 없음) → 없으면 '사람 확인'
  3. 그 재질의 법 기준표와 숫자 맞춰 보기(단위 + 기준값). '가열조리용' 같은 글자는 보지 않고 숫자만
     → 맞는 줄이 없거나 깊이가 갈리면 '사람 확인'
     → 깊이 확정(2.5cm 이상 / 미만 — 수치는 표에서)
  3-1. 세부 구분까지 정해졌나? 가열조리용 여부(재질 코드명 글자 — 재질은 이미 확인하고 넘어옴), 용량
     → 못 정하면 '세부만 확인'(깊이는 그대로 씀)
  3-2. 실제 측정값이 기준 안에 들어오나? → 넘거나 측정값이 비면 '부적합 의심, 사람 확인'
  3-3. 예전 검역이력과 같은가? → 다르면 판정은 성적서대로, '이력과 다름' 메모만
  결과는 재질별로 따로, 근거(기준표 줄)와 함께. 한 재질이 '사람 확인'이어도 다른 재질에는 영향 없음.
"""

import re

from pydantic import BaseModel

from app.a3_judge.spec_class.family import families_in
from app.a3_judge.spec_class.law_table import _cond_text, unit_kind
from app.a3_judge.spec_class.parse import canonical

SKIP = "건너뜀"
HUMAN = "사람 확인"
DETAIL = "세부만 확인"
SUSPECT = "부적합 의심"
OK = "확정"

_TAG = re.compile(r"\[단위\s*([^\]]+)\]")
_ITEM = re.compile(r"(\S+)\s+([\d.]+)(?:\s*→\s*(.+))?")
_NOT_DETECTED = re.compile(r"^(불검출|ND|N\.D\.?|검출\s*안\s*됨|-)$", re.I)


class SampleTest(BaseModel):
    """성적서 검체 하나(재질 하나)의 시험 숫자."""

    material: str
    part: str = ""
    unit: str = ""
    limits: dict[str, float] = {}  # 항목 → 기준값(예: 납 8)
    results: dict[str, str] = {}  # 항목 → 측정값 글자(예: '0', '불검출')
    record_no: str = ""
    model: str = ""  # 검체 모델(실적DB 제품명, 12/09)
    manual: list[str] = []  # 담당자가 직접 넣은 항목(manual_items, 12/09)


class SpecResult(BaseModel):
    material: str
    family: str = ""
    outcome: str = SKIP  # 건너뜀 · 사람 확인 · 세부만 확인 · 부적합 의심 · 확정
    step: str = ""  # 멈춘 단계(1·2·3·3-1·3-2) — 확정이면 ''
    depth: str = ""  # '깊이 2.5cm 미만'
    value: str = ""  # 칸에 쓸 글자(깊이 + 세부)
    basis: str = ""  # 근거: 기준표 줄
    missing: list[str] = []  # 기준표 줄에는 있는데 성적서에 없는 항목(예: 비소, 12/09 LSY)
    missing_limits: dict[str, float] = {}  # 그 항목의 공전 기준값(맞춘 줄이 하나로 정해질 때만)
    manual: list[str] = []  # 담당자가 직접 넣은 항목
    unit: str = ""
    numbers: str = ""  # 근거: 성적서 숫자
    memo: str = ""
    record_no: str = ""
    part: str = ""  # 검체 부위(부위 이름 붙이기, 12/09)


def parse_tag(part: str) -> tuple[str, dict[str, float], dict[str, str]]:
    """검체 부위의 '[단위 µg/cm2 | 납 8 → 0 | 카드뮴 0.7 → 불검출]' → (단위, 기준값, 측정값)."""
    m = _TAG.search(part or "")
    if not m:
        return "", {}, {}
    unit, *rest = [x.strip() for x in m.group(1).split("|")]
    limits: dict[str, float] = {}
    results: dict[str, str] = {}
    for x in rest:
        if p := _ITEM.match(x):
            limits[p.group(1)] = float(p.group(2))
            if p.group(3) is not None and p.group(3).split("=")[0].strip():
                results[p.group(1)] = p.group(3).split("=")[0].strip()
    return unit, limits, results


def parse_verdicts(part: str) -> dict[str, str]:
    """'[단위 … | 납 8 → 0 = 적합]' → {'납': '적합'} (성적서 판정 글자, 12/09 LSY). 없으면 {}."""
    m = _TAG.search(part or "")
    if not m:
        return {}
    out: dict[str, str] = {}
    for x in m.group(1).split("|")[1:]:
        if (p := _ITEM.match(x.strip())) and p.group(3) and "=" in p.group(3):
            if v := p.group(3).split("=", 1)[1].strip():
                out[p.group(1)] = v
    return out


def _heat(material: str) -> bool | None:
    if "가열조리용" not in material:
        return None
    return "이외" not in material


def _measured(text: str) -> float | None:
    t = (text or "").strip()
    if _NOT_DETECTED.match(t):
        return 0.0
    m = re.search(r"[\d.]+", t)
    return float(m.group(0)) if m else None


def _depth_of(r: dict) -> str:
    if r.get("flat"):
        return "flat"
    if r.get("depth_max_cm") is not None:
        return f"깊이 {r['depth_max_cm']:g}cm 미만"
    if r.get("depth_min_cm") is not None:
        return f"깊이 {r['depth_min_cm']:g}cm 이상"
    return ""


def judge_sample(s: SampleTest, table: dict | None, history_spec: str = "") -> SpecResult:
    """검체 하나 → 그림의 단계대로 판정."""
    out = SpecResult(
        material=s.material, record_no=s.record_no, part=s.part, manual=list(s.manual), unit=s.unit
    )
    fams = families_in([s.material])
    # 1. 가려야 하는 재질인가?
    if not fams:
        out.step = "1"
        return out
    fam = out.family = fams[0]
    rows = [r for r in (table or {}).get(fam) or [] if isinstance(r, dict)]
    out.numbers = " · ".join(
        f"{k} 기준 {v:g}" + (f" 측정 {s.results[k]}" if k in s.results else "")
        for k, v in s.limits.items()
    )
    if s.unit:
        out.numbers = f"{s.unit} · {out.numbers}" if out.numbers else s.unit
    # 2. 기준 숫자가 다 있나? (그 재질 공전 표 항목)
    # 비교할 항목 = 그 재질 표 모든 줄에 공통인 항목(납·카드뮴). 한 줄에만 있는 항목(가열조리용의 비소 등)이
    # 없다고 멈추지 않는다 — 줄을 맞춘 뒤 참고로만 알린다(12/09 LSY: 비소 없는 예전 성적서가 2단계에서 멈추던 것)
    keysets = [list(r.get("limits") or {}) for r in rows]
    common = [k for k in (keysets[0] if keysets else []) if all(k in ks for ks in keysets)]
    need = common or list(dict.fromkeys(k for ks in keysets for k in ks))
    if not rows or not need:
        out.outcome, out.step = HUMAN, "2"
        out.memo = f"{fam}: 공전 구분 표를 읽지 못함 — 사람 확인"
        return out
    lacking = [k for k in need if k not in s.limits]
    if lacking or not s.unit:
        out.outcome, out.step = HUMAN, "2"
        out.missing = lacking
        # 기준값 미리 채우기: 단위가 같은 표 줄들의 값이 하나로 모일 때만(아니면 빈칸, 12/09 LSY)
        kind = unit_kind(s.unit)
        same = [r.get("limits") or {} for r in rows if not kind or r.get("unit") == kind]
        out.missing_limits = {
            k: vals.pop() for k in lacking if len(vals := {lm[k] for lm in same if k in lm}) == 1
        }
        what = ", ".join(lacking) if lacking else "단위"
        out.memo = f"{fam}: 성적서에 기준 숫자 없음({what}) — 사람 확인"
        return out
    # 3. 법 기준표와 숫자 맞춰 보기(단위 + 기준값, 글자는 보지 않음)
    kind = unit_kind(s.unit)
    hits = [
        r
        for r in rows
        if r.get("unit") == kind
        and all(
            k in (r.get("limits") or {}) and abs(r["limits"][k] - s.limits[k]) < 1e-9 for k in need
        )
    ]
    if not hits:
        out.outcome, out.step = HUMAN, "3"
        out.memo = f"{fam}: 성적서 기준({out.numbers})과 맞는 공전 표 줄이 없음 — 사람 확인"
        return out
    depths = {d for r in hits if (d := _depth_of(r))}
    real = depths - {"flat"}
    if len(real) > 1 or not depths:
        out.outcome, out.step = HUMAN, "3"
        out.memo = f"{fam}: 성적서 숫자로 깊이가 갈림({' / '.join(sorted(real)) or '깊이 없음'}) — 사람 확인"
        return out
    not_in_report = sorted({k for r in hits for k in (r.get("limits") or {}) if k not in s.limits})
    # 깊이 확정. 평판 줄만 맞으면 '평판'(채울 수 없음), 깊이 줄과 함께면 깊이 줄
    out.depth = real.pop() if real else "평판"
    same = [r for r in hits if _depth_of(r) in (out.depth, "flat")] if out.depth != "평판" else hits
    deep = [r for r in same if not r.get("flat")] or same
    # 3-1. 세부 구분(가열조리용 여부·용량)
    heat = _heat(s.material)
    cand = deep
    if any(r.get("heat") is not None for r in cand):
        cand = [r for r in cand if r.get("heat") in (None, heat)] if heat is not None else cand
    conds = {_cond_text(r) for r in cand}
    heats = {r.get("heat") for r in cand}
    out.basis = " / ".join(sorted({r.get("label") or _cond_text(r) for r in cand if r}))
    heat_txt = "가열조리용" if heat is True else ""
    if len(conds) == 1 and len(heats) == 1:
        out.value = ", ".join(x for x in (_cond_text(cand[0]) or out.depth, heat_txt) if x)
        out.outcome = OK
    else:
        out.value = ", ".join(x for x in (out.depth, heat_txt) if x)
        out.outcome, out.step = DETAIL, "3-1"
        lack = []
        if len(heats) > 1:
            lack.append("가열조리용 여부")
        if len({(r.get("volume_min_ml"), r.get("volume_max_ml")) for r in cand}) > 1:
            lack.append("용량")
        out.memo = f"{fam}: 깊이는 확정, 세부({'·'.join(lack) or '구분'}) 정보 없음 — 세부만 확인"
    # 12/09 LSY: 맞춘 줄(가열조리용 등)이 요구하는 항목이 성적서에 없으면 확정하지 않고 사람 확인(값은 후보로 남김)
    req_missing = sorted({k for r in cand for k in (r.get("limits") or {}) if k not in s.limits})
    if req_missing:
        out.outcome, out.step = HUMAN, "3-1"
        out.missing = req_missing
        lims = [r.get("limits") or {} for r in cand]
        out.missing_limits = {
            k: lims[0][k]
            for k in req_missing
            if len({lm.get(k) for lm in lims}) == 1 and k in lims[0]
        }
        extra = (
            f"{fam}: 이 구분({out.value}) 기준에 있는 {', '.join(req_missing)}이(가) 성적서에 없음"
            " — 사람 확인(개정 전 성적서일 수 있음)"
        )
        out.memo = f"{out.memo} / {extra}" if out.memo else extra
    elif not_in_report:
        ref = f"참고: 성적서에 {', '.join(not_in_report)} 기준 없음(지금 공전 표에는 있음 — 개정 전 성적서일 수 있음)"
        out.memo = f"{out.memo} / {ref}" if out.memo else ref
    # 3-2. 측정값이 기준 안인가?
    bad, empty = [], []
    for k in need:
        v = _measured(s.results.get(k, ""))
        if v is None:
            empty.append(k)
        elif v > s.limits[k] + 1e-12:
            bad.append(f"{k} {s.results[k]} > {s.limits[k]:g}")
    if bad:
        out.outcome, out.step = SUSPECT, "3-2"
        extra = f"{fam}: 기준 초과: {', '.join(bad)} — 부적합 의심, 사람 확인"
        out.memo = f"{out.memo} / {extra}" if out.memo else extra
    if empty:
        # 측정값이 '없음'은 부적합이 아니라 기록이 없는 것(12/08 전에 등록한 실적은 측정값을 저장하지 않음, 12/09 LSY)
        extra = (
            f"{fam}: 성적서 측정값 기록 없음({', '.join(empty)}) — 기준 안인지 확인 못 함"
            " (탭 2에서 성적서를 다시 가져오면 채워짐)"
        )
        out.memo = f"{out.memo} / {extra}" if out.memo else extra
    # 3-3. 예전 검역이력과 같은가? 다르면 메모만
    if history_spec and out.value and canonical(history_spec) != canonical(out.value):
        extra = f"예전 검역이력은 '{history_spec}' — 이력과 다름(판정은 성적서·공전 기준)"
        out.memo = f"{out.memo} / {extra}" if out.memo else extra
    return out


def judge_report(
    samples: list[SampleTest], table: dict | None, history_spec: str = ""
) -> list[SpecResult]:
    """0. 검체(재질)마다 따로. 4종이 아닌 재질은 결과에서 뺀다(건너뜀). 같은 재질 검체가 여럿이면 모두 남긴다."""
    return [r for r in (judge_sample(s, table, history_spec) for s in samples) if r.outcome != SKIP]


def combine(results: list[SpecResult]) -> str:
    """칸에 쓸 글자: 재질이 하나면 그 값, 여럿이면 '유리제: …; 도자기제: …'. 값이 같은 것은 한 번만."""
    vals: dict[str, list[str]] = {}
    for r in results:
        if r.value and r.value not in vals.setdefault(r.family, []):
            vals[r.family].append(r.value)
    if not vals:
        return ""
    if len(vals) == 1:
        return " / ".join(next(iter(vals.values())))
    return "; ".join(f"{f}: {' / '.join(v)}" for f, v in vals.items() if v)
