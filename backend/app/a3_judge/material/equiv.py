"""라벨 표기 ↔ 재질 코드명이 같은 재질인지. 순수 함수. 담당: LSY [재사용·개선] A3-1 (기존 material_equiv.py)

예(AGENTS 4-5): 라벨 '불소수지' / '불소수지 코팅' = 코드명 '금속제(불소수지도장)'.
쓰는 곳: 이전 신고 재질과 라벨이 다를 때 경고(label_diff.py), 담당자가 고른 재질 확인.

판정은 세 가지 — 'same'(같음) · 'different'(다름) · 'unknown'(모름 → 확인 필요). 애매하면 unknown(보수적).
1) 약어표(Supabase material_aliases)로 바꿔서 코드명과 같으면 same
2) 띄어쓰기·표기 차이(스테인리스/스테인레스, 코팅/도장)를 없애고 같으면 same
3) 코드명 '바탕(세부)'에서 라벨이 세부의 핵심어를 담으면 same ('불소수지 코팅' ↔ '금속제(불소수지도장)')
4) 라벨이 바탕에서 '제'만 뺀 말이면 same ('유리' ↔ '유리제'). 단 코드명에 세부가 있으면 unknown
   ('금속' ↔ '금속제(불소수지도장)': 코팅이 있는지 라벨만으로 모름)
5) 라벨이 다른 공식 코드명(또는 약어)으로 읽히면 different, 아무것도 아니면 unknown
6) 오타(12/08 LSY): 한쪽이 공식 코드명이 아니고, 그와 가장 비슷한 공식 코드명이 다른 쪽 하나뿐이면 same
   ('무착색유리제(가열조용)' ↔ '무착색유리제(가열조리용)'). '가열조리용이외'처럼 다른 코드명이 비슷하면 안 맞춤
   안전 규칙(12/09 LSY, _safe_edit): 아래면 비슷해도 고치지 않는다(뜻이 바뀌는 글자일 수 있음)
   - 고칠 글자가 TYPO_MAX_CHARS개 넘음
   - 영문·숫자가 바뀜(PP↔PE, 수지 종류·번호)
   - 이름 바탕이나 괄호 안 말의 맨 앞·맨 뒤 글자가 바뀜('무'착색, 가열조리용'이외', '강화'유리제)
"""

import re
from difflib import SequenceMatcher
from typing import Literal

Verdict = Literal["same", "different", "unknown"]

# 오타로 볼 비슷함 기준(글자 맞추기용, 법령 수치 아님) — 가장 비슷한 것이 2등보다 이만큼은 더 비슷해야 함
TYPO_MIN = 0.9
TYPO_GAP = 0.05
TYPO_MAX_CHARS = 2  # 오타로 고칠 수 있는 글자 수(빠짐·바뀜·더해짐 합)

# 표기만 다른 말(앞 → 뒤로 맞춤). 재질 판정 기준이 아니라 글자 맞추기용
SPELLING = (
    ("스테인리스", "스테인레스"),
    ("STAINLESSSTEEL", "스테인레스"),
    ("STAINLESS", "스테인레스"),
    ("스테인레스스틸", "스테인레스"),  # 11/30 A사 라벨 '금속제(스테인레스 스틸)'
    ("스테인레스강", "스테인레스"),
    ("코팅", "도장"),
    ("코트", "도장"),
)
COATING_WORDS = ("도장", "가공")  # 세부의 핵심어를 뽑을 때 떼는 말
_PAREN_RE = re.compile(r"^(?P<base>[^(（]+)[(（](?P<detail>[^)）]*)[)）]\s*$")


def squash(text: str) -> str:
    """비교용: 띄어쓰기 없애고 영문은 대문자, 표기 차이를 맞춘다."""
    s = re.sub(r"\s+", "", text or "").upper()
    for a, b in SPELLING:
        s = s.replace(a, b)
    return s


def split_code_name(name: str) -> tuple[str, str]:
    """'금속제(불소수지도장)' → ('금속제', '불소수지도장'). 괄호가 없으면 (이름, '')."""
    m = _PAREN_RE.match((name or "").strip())
    if not m:
        return (name or "").strip(), ""
    return m.group("base").strip(), m.group("detail").strip()


def _core(detail: str) -> str:
    s = squash(detail)
    for w in COATING_WORDS:
        s = s.replace(w, "")
    return s


def _ratio(a: str, b: str) -> float:
    return SequenceMatcher(None, a, b).ratio()


def typo_of(text: str, names: set[str] | frozenset[str]) -> str:
    """공식 코드명의 뚜렷한 오타면 그 코드명, 아니면 ''(12/09 LSY 안전 검사 뒤 엄격하게 바꿈).

    고치는 경우는 하나뿐: 공식 이름에서 **한글 1글자만 빠진** 모양이고, 그 글자가 말 가운데이며,
    글자 1~2개를 빼서 이 모양이 되는 공식 이름이 그것 하나뿐일 때. 바뀐 글자·더해진 글자는 고치지 않는다.
    (scripts/check_typo_safety.py로 공식 목록 전체에 1~2글자 오타를 넣어 다른 이름으로 고쳐지는 것이 없는지 확인)
    """
    t = squash(text)
    sq = {squash(n): n for n in names if n}
    if not t or t in sq:
        return ""
    near = [k for k in sq if 0 < len(k) - len(t) <= TYPO_MAX_CHARS and _dropped_only(t, k)]
    if len(near) != 1 or len(near[0]) - len(t) != 1:
        return ""
    # 다른 공식 이름에서 글자 1개가 더해지거나 바뀐 모양으로도 읽히면 고치지 않음
    # ('강유리제' = 유리제+강? 강화유리제-화? · '무색유리제' = 착색→무색?)
    if any(k != near[0] and _one_edit(t, k) for k in sq):
        return ""
    return sq[near[0]] if _safe_edit(t, near[0]) else ""


def _one_edit(a: str, b: str) -> bool:
    """a에서 글자 1개를 빼거나 바꾸면 b인지."""
    if len(a) == len(b):
        return sum(x != y for x, y in zip(a, b, strict=True)) == 1
    if len(a) == len(b) + 1:
        return any(a[:i] + a[i + 1 :] == b for i in range(len(a)))
    return False


def _edges(name: str) -> set[int]:
    """바탕 이름과 괄호 안 말의 맨 앞·맨 뒤 글자 위치(이 글자가 바뀌면 뜻이 바뀔 수 있음)."""
    out: set[int] = set()
    for m in re.finditer(r"[^()（）]+", name):
        out |= {m.start(), m.end() - 1}
    return out


def _safe_edit(typo: str, name: str) -> bool:
    """typo → name 고침이 '단어 가운데 한글 몇 글자'뿐인지."""
    edges = _edges(name)
    changed = 0
    for op, i1, i2, j1, j2 in SequenceMatcher(None, typo, name, autojunk=False).get_opcodes():
        if op == "equal":
            continue
        seg = typo[i1:i2] + name[j1:j2]
        changed += max(i2 - i1, j2 - j1)
        if not re.fullmatch(r"[가-힣]+", seg):
            return False
        # 빠진 글자는 name의 j1..j2, 더해진 글자는 그 자리(j1) — 앞·뒤 끝을 건드리면 안 됨
        spots = set(range(j1, j2)) or {j1, j1 - 1}
        if spots & edges or j1 >= len(name):
            return False
    return 0 < changed <= TYPO_MAX_CHARS


def _dropped_only(typo: str, name: str) -> bool:
    """typo가 name에서 글자 몇 개만 빠진 것인지(순서 유지)."""
    it = iter(name)
    return len(typo) < len(name) and all(ch in it for ch in typo)


def compare(
    label: str,
    code_name: str,
    aliases: dict[str, str] | None = None,
    known: set[str] | frozenset[str] | None = None,
) -> Verdict:
    """라벨 표기 1개 ↔ 재질 코드명 1개."""
    if not (label or "").strip() or not (code_name or "").strip():
        return "unknown"
    lower = {k.lower(): v for k, v in (aliases or {}).items()}
    mapped = lower.get(label.strip().lower(), label.strip())
    target = squash(code_name)
    if squash(mapped) == target or squash(label) == target:
        return "same"
    base, detail = split_code_name(code_name)
    lab = squash(mapped)
    names = set(known or ()) | set(lower.values())
    # 라벨도 세부가 있는 공식 코드명이고 코드명과 다르면 다른 재질(12/08 LSY: '…(가열조리용이외)'가
    # 세부 핵심어 '가열조리용'을 품어서 '…(가열조리용)'과 같다고 보던 것)
    known_sq = {squash(n) for n in names}
    if (
        split_code_name(mapped)[1] and lab in known_sq and target in known_sq
    ):  # 둘 다 공식 코드명일 때만
        return "different"
    if detail:
        core = _core(detail)
        if core and core in lab:
            return "same"
    if lab and squash(base).removesuffix("제") == lab.removesuffix("제"):
        return "unknown" if detail else "same"
    # 6) 오타: 어느 한쪽이 공식 코드명의 뚜렷한 오타면 같은 재질로(12/08 LSY)
    if names and (
        squash(typo_of(mapped, names)) == target or squash(typo_of(code_name, names)) == lab
    ):
        return "same"
    if any(squash(n) == lab for n in names):
        return "different"
    return "unknown"


def compare_sets(
    labels: list[str],
    code_names: list[str],
    aliases: dict[str, str] | None = None,
    known: set[str] | frozenset[str] | None = None,
) -> dict[str, Verdict]:
    """라벨 표기마다: 코드명 중 하나와 same이면 same, 모두 different면 different, 아니면 unknown."""
    out: dict[str, Verdict] = {}
    for lab in labels:
        verdicts = [compare(lab, c, aliases, known) for c in code_names]
        if "same" in verdicts:
            out[lab] = "same"
        elif verdicts and all(v == "different" for v in verdicts):
            out[lab] = "different"
        else:
            out[lab] = "unknown"
    return out
