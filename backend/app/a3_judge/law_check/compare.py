"""시험성적서 시험 결과 ↔ 공전 규격 대조(12/09 LSY). 순수 함수, AI 없음. 담당: LSY [신규]

실적에 쓰인 성적서 검체마다 두 판정이 둘 다 맞을 때만 '기준 이내':
  ① 성적서 판정 글자(적합/부적합)  ② 측정값 ≤ 기준값
그리고 성적서 기준값이 공전 표의 기준값과 같은지 본다(다르면 공전 개정 가능성 → 확인 필요, 12/09 담당자 결정).
공전 기준값은 법령자료 공전 원문에서 읽은 표(spec_class/law_table)를 쓴다 — 하드코딩 없음.
값은 바꾸지 않는다. 결과는 실적 칸 근거 한 줄(+ 확인·부적합이면 칸 표시)로만 보인다.
"""

from pydantic import BaseModel

from app.a3_judge.spec_class.family import families_in
from app.a3_judge.spec_class.judge_report import _NOT_DETECTED
from app.a3_judge.spec_class.law_table import unit_kind

WITHIN = "기준 이내"
CHECK = "확인 필요"
SUSPECT = "부적합 의심"
_RANK = {WITHIN: 0, CHECK: 1, SUSPECT: 2}


class Sample(BaseModel):
    material: str = ""
    unit: str = ""
    limits: dict[str, float] = {}
    results: dict[str, str] = {}
    verdicts: dict[str, str] = {}


class LawCheck(BaseModel):
    outcome: str = ""  # '' = 대조할 숫자 없음
    note: str = ""
    flag: bool = False  # 칸을 확인 필요로 표시할지(부적합 의심 · 기준 다름)


def _num(text: str) -> float | None:
    t = (text or "").strip()
    if _NOT_DETECTED.match(t):
        return 0.0
    try:
        return float(t.split()[0])
    except (ValueError, IndexError):
        return None


def _law_values(material: str, unit: str, item: str, table: dict) -> set[float]:
    kind = unit_kind(unit)
    out: set[float] = set()
    for fam in families_in([material]):
        for r in table.get(fam) or []:
            if isinstance(r, dict) and r.get("unit") == kind and item in (r.get("limits") or {}):
                out.add(float(r["limits"][item]))
    return out


def check_sample(s: Sample, table: dict) -> tuple[str, list[str], bool]:
    """검체 하나 → (결과, 이유 목록, 칸 표시 여부)."""
    outcome, why, flag = WITHIN, [], False

    def worse(o: str, w: str, f: bool = False) -> None:
        nonlocal outcome, flag
        if _RANK[o] > _RANK[outcome]:
            outcome = o
        why.append(w)
        flag = flag or f

    for item, lim in s.limits.items():
        got = s.results.get(item, "")
        val = _num(got)
        ver = s.verdicts.get(item, "")
        if "부적합" in ver:
            worse(SUSPECT, f"{item}: 성적서 부적합", True)
        if val is None:
            worse(CHECK, f"{item}: 측정값 없음")
        elif val > lim:
            worse(SUSPECT, f"{item}: {got} > 기준 {lim:g}", True)
        if not ver:
            worse(CHECK, f"{item}: 판정 칸 없음")
        law = _law_values(s.material, s.unit, item, table)
        if not law:
            worse(CHECK, f"{item}: 공전 기준 못 찾음")
        elif all(abs(lim - v) > 1e-9 for v in law):
            law_txt = "·".join(f"{v:g}" for v in sorted(law))
            worse(CHECK, f"{item}: 성적서 기준 {lim:g} ≠ 공전 {law_txt}(개정 가능성)", True)
    return outcome, why, flag


def check(samples: list[Sample], table: dict, record_no: str = "") -> LawCheck:
    """실적 성적서 검체들 → 근거 한 줄. 기준 숫자가 하나도 없으면 빈 결과(표시 안 함)."""
    rows = [s for s in samples if s.limits]
    if not rows:
        return LawCheck()
    outcome, why, flag = WITHIN, [], False
    shown: list[str] = []
    for s in rows:
        o, w, f = check_sample(s, table)
        if _RANK[o] > _RANK[outcome]:
            outcome = o
        why += [f"{s.material} {x}" for x in w]
        flag = flag or f
        for item, lim in s.limits.items():
            ver = s.verdicts.get(item, "")
            shown.append(
                f"{item} {lim:g} 이하 → {s.results.get(item) or '없음'}{', ' + ver if ver else ''}"
            )
    head = f"공전 대조({record_no}): {outcome}" if record_no else f"공전 대조: {outcome}"
    body = " / ".join(dict.fromkeys(why)) if why else " / ".join(dict.fromkeys(shown))
    return LawCheck(outcome=outcome, note=f"{head} ({body})", flag=flag)
