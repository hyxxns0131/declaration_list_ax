"""색상 검사 — 실적 시험성적서 검체 색 ↔ 현품 부위 색. 순수 함수. 담당: LSY [재사용·개선] A3-6 (기존 color_check.py)

RULES 11-8: 재질이 같아도 검체 색과 현품 색이 다르면 그 실적을 쓸 수 없고 추가 정밀검사.
비고 "○○실적과 ○○ 부분의 색상이 달라 추가 정밀검사 필요". 사진으로 추정한 색은 쓰지 않는다(서류 색만).

부위 맞추기: 검체 부위 이름으로 안쪽/바깥쪽을 정한다.
- 안쪽(내부·안쪽·내면·내색) → 현품 내색(검역이력 '색상' 칸)
- 바깥쪽(외부·바깥·외면·외색) → 현품 외색('외색' 칸)
- 부위가 비었거나 모르는 부위(몸체·접시 등) → 내색과 비교(기존 방식)
부위 묶음마다: 검체 색 중 하나라도 같으면 같음(세트 제품은 검체 색이 여럿), 모두 사전으로 확실히 다르면 다름,
그 밖(기록 없음·사전에 없는 색 이름)은 모름. 전체: 한 부위라도 다르면 다름, 모두 같으면 같음, 아니면 모름(확인 필요).
같은 색 판정은 color/families.py 사전(같은 이름을 옮긴 것만).
"""

import re
from typing import Literal

from pydantic import BaseModel
from pydantic import Field as PField

from app.a3_judge.color.families import color_group
from app.core.schema.record import Record

Side = Literal["inner", "outer"]
SIDE_NAME = {"inner": "안쪽(내색)", "outer": "바깥쪽(외색)"}
INNER_WORDS = ("내부", "안쪽", "내면", "내색", "속면")
OUTER_WORDS = ("외부", "바깥", "외면", "외색", "겉면")


def color_words(text: str) -> set[str]:
    """색 표기 → 비교용 낱말. 'WHITE(흰색)' → {'WHITE', '흰색'} + 사전 묶음 이름."""
    parts = re.split(r"[()（）/,·]", text or "")
    words = {p.strip().upper() for p in parts if p.strip()}
    return words | {g for w in words if (g := color_group(w))}


def _known(words: set[str]) -> bool:
    return any(color_group(w) for w in words)


def part_side(part: str) -> Side:
    p = (part or "").replace(" ", "")
    if any(w in p for w in OUTER_WORDS):
        return "outer"
    return "inner"  # 안쪽 낱말이거나, 부위가 없거나 모르면 내색과 비교(기존 방식)


Verdict = Literal["same", "different", "unknown"]


class SideCheck(BaseModel):
    side: Side
    parts: list[str] = PField(default_factory=list)  # 검체 부위 이름들
    sample_colors: list[str] = PField(default_factory=list)
    product_color: str = ""
    verdict: Verdict = "unknown"


class ColorCheck(BaseModel):
    ok: bool | None = None  # True 같음 · False 다름 · None 확인 필요
    sides: list[SideCheck] = PField(default_factory=list)

    def different_parts(self) -> str:
        """다른 부위 이름(비고용). 검체 부위 이름이 있으면 그것, 없으면 안쪽·바깥쪽."""
        names: list[str] = []
        for s in self.sides:
            if s.verdict == "different":
                names += [p for p in s.parts if p] or [SIDE_NAME[s.side]]
        return ", ".join(dict.fromkeys(names))


def _judge_side(samples: list[str], product: str) -> Verdict:
    mine = color_words(product)
    if not mine or not samples:
        return "unknown"
    words = [color_words(s) for s in samples]
    if any(mine & w for w in words):
        return "same"
    if _known(mine) and all(_known(w) for w in words):
        return "different"
    return "unknown"


def check_record(rec: Record, inner: str, outer: str = "") -> ColorCheck:
    """실적 1개의 검체 색 ↔ 현품 내색·외색."""
    groups: dict[Side, SideCheck] = {}
    for s in rec.sample_parts:
        if not (s.color or "").strip():
            continue
        side = part_side(s.part or "")
        g = groups.setdefault(
            side, SideCheck(side=side, product_color=outer if side == "outer" else inner)
        )
        g.parts.append((s.part or "").strip())
        g.sample_colors.append(s.color.strip())
    if not groups:
        return ColorCheck(ok=None)
    for g in groups.values():
        g.verdict = _judge_side(g.sample_colors, g.product_color)
    verdicts = {g.verdict for g in groups.values()}
    ok = False if "different" in verdicts else True if verdicts == {"same"} else None
    return ColorCheck(ok=ok, sides=list(groups.values()))
