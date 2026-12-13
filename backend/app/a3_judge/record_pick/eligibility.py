"""쓸 수 있는 실적인지: 같은 공장, 같은 품명, 재질 모두 포함. 순수 함수. 담당: LSY [재사용] A3-2

기존 precise.match_by·covers·covers_product (RULES 11-8)
- 같은 공장: 업소코드가 같거나, 코드가 달라도 주소가 같으면 같은 공장(코드 갱신 추정)
- 같은 품명: 부속품만 신고할 때는 본품 실적을 쓸 수 있다(한 방향). 실적 품명이 비어 있으면 품명으로 거르지 않는다.
- 재질: 실적 재질이 제품 재질을 모두 포함해야 한다(실적 재질이 더 많은 것은 문제없음).
"""

import re

from app.a3_judge.factory.same_factory import same_factory
from app.a3_judge.record_pick.spare_rule import same_product
from app.core.schema.record import Record

_COUNT = re.compile(r"\s*[(（]\s*\d+\s*[)）]\s*$")  # 'PP(1)'의 '(1)' — 검체 번호, 재질 이름 아님


def _split_plus(text: str) -> list[str]:
    """괄호 밖 '+'에서 나눈다('PP(1)+금속제' → ['PP(1)', '금속제'])."""
    out, buf, depth = [], [], 0
    for ch in text or "":
        depth += ch in "(（"
        depth -= ch in ")）" and depth > 0
        if ch == "+" and depth == 0:
            out.append("".join(buf))
            buf = []
        else:
            buf.append(ch)
    out.append("".join(buf))
    return [t.strip() for t in out if t.strip()]


def material_set(materials: list[str]) -> set[str]:
    """검체 재질 표기 정리: '+'로 합친 것은 나누고, 끝의 검체 번호 '(1)'은 뗀다(12/09).
    맨 바탕 이름('금속제')을 세부 코드명('금속제(…)')과 같다고 보지는 않는다(추측 금지 → 확인 필요로 남김)."""
    return {_COUNT.sub("", t) for m in materials for t in _split_plus(m)}


def factory_match(rec: Record, code: str, address: str) -> str | None:
    """'코드' · '주소' · None (factory/same_factory.py)"""
    return same_factory(code, address, rec.factory_code, rec.factory_address)


def covers_product(name_ko: str, rec: Record, spare_to_main: bool = True) -> bool:
    """실적 품명이 이 제품을 덮는지(부속품 → 본품 실적 한 방향, record_pick/spare_rule.py)."""
    return same_product(name_ko, rec.product_names, spare_to_main)


def covers_materials(materials: list[str], rec: Record) -> bool:
    return bool(materials) and material_set(materials) <= material_set(rec.materials)
