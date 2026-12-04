"""해외제조업소 회사명 맞추기(표기 차이). 순수 함수. 담당: LSY A3-3 (12/03)

서류의 제조사 이름과 식약처 등록 이름이 회사 형태 글자만 다른 경우가 많다
(예: 'ABC CO., LTD.' ↔ 'ABC COMPANY LIMITED', 'ABC ELECTRIC' ↔ 'ABC ELECTRIC CO.,LTD').
- core_name: 회사 형태 글자(CO, LTD, LIMITED, COMPANY, CORP, INC …)를 뺀 핵심 이름
- name_variants: 식약처 API로 다시 찾아볼 이름(핵심 이름 + 흔한 회사 형태). core/mfds.factories는 정규화 이름이
  완전히 같은 것만 돌려주므로, 등록 이름이 될 법한 형태를 몇 개 만들어 차례로 찾는다.
- name_score: 핵심 낱말이 겹치는 정도(0~1). 공장을 확정하지 않는다 — 확정은 주소 점수(address.py)와 담당자.
"""

import re

# 회사 형태 낱말(대문자). 이 낱말만 다르면 같은 회사로 본다.
FORM_WORDS = {
    "CO",
    "COMPANY",
    "LTD",
    "LIMITED",
    "CORP",
    "CORPORATION",
    "INC",
    "INCORPORATED",
    "LLC",
    "GMBH",
    "AG",
    "SA",
    "SRL",
    "SPA",
    "BV",
    "PTE",
    "PVT",
    "PLC",
    "KK",
    "JSC",
    "MFG",
    "MANUFACTURING",
    "MANUFACTORY",
    "FACTORY",
    "INDUSTRIAL",
    "INDUSTRY",
    "INDUSTRIES",
    "GROUP",
    "HOLDINGS",
    "TRADING",
    "THE",
}
# 다시 찾아볼 때 붙여 보는 흔한 등록 형태(많이 쓰는 순)
SUFFIXES = (
    "CO., LTD.",
    "CO.,LTD.",
    "CO., LTD",
    "COMPANY LIMITED",
    "LIMITED",
    "CORPORATION",
    "INC.",
)
MAX_VARIANTS = 6  # 식약처 API 호출 수를 늘리지 않게(결과는 core에서 24시간 캐시)


def _words(name: str) -> list[str]:
    return [w for w in re.split(r"[^A-Z0-9]+", (name or "").upper().replace("&", " AND ")) if w]


def core_words(name: str) -> list[str]:
    ws = _words(name)
    core = [w for w in ws if w not in FORM_WORDS]
    return core or ws  # 전부 형태 낱말이면 원래 낱말


def core_name(name: str) -> str:
    return " ".join(core_words(name))


def same_company(a: str, b: str) -> bool:
    """회사 형태 글자만 다르면 같은 회사."""
    ca, cb = core_name(a), core_name(b)
    return bool(ca) and ca.replace(" ", "") == cb.replace(" ", "")


def name_score(a: str, b: str) -> float:
    """핵심 낱말 겹침(자카드). 붙여 쓴 낱말('ABCELECTRIC')도 같게 보도록 이어 붙인 글자가 같으면 1."""
    if same_company(a, b):
        return 1.0
    sa, sb = set(core_words(a)), set(core_words(b))
    if not sa or not sb:
        return 0.0
    return len(sa & sb) / len(sa | sb)


def name_variants(name: str) -> list[str]:
    """원래 이름 다음에 다시 찾아볼 이름들(원래 이름은 넣지 않는다)."""
    core = core_name(name)
    if not core:
        return []
    out: list[str] = []
    for v in (core, *(f"{core} {s}" for s in SUFFIXES)):
        if v.replace(" ", "") != re.sub(r"[^A-Z0-9]", "", (name or "").upper()) and v not in out:
            out.append(v)
    return out[:MAX_VARIANTS]
