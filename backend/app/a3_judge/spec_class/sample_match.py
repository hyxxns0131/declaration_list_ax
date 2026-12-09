"""재질 구분 검체 짝짓기 (LSY 12/09).

실적 하나에 검체가 여러 개일 때, 이 행에 쓸 검체만 고른다.
- ③ 실적에만 섞인 다른 제품 검체: 검체 모델(실적DB 제품명)이 행 모델과 다르면 뺀다.
- A사 부분품 따로 신고: 부분품 행은 부분품 줄 낱말과 부위가 겹치는 검체만 쓴다.
- ② 세트 행: 남는 검체가 없고 다른 모델 검체만 있으면 '행 나누기 필요'(자동으로 나누지 않음).
단어 목록은 코드에 두지 않고 행·검체 글자끼리 겹치는지로만 가린다.
"""

from __future__ import annotations

import re

from pydantic import BaseModel

_WORD = re.compile(r"[0-9A-Za-z가-힣]{2,}")
_NORM = re.compile(r"[^0-9A-Za-z]")


def words(text: str) -> set[str]:
    return {w.lower() for w in _WORD.findall(text or "")}


def norm_model(text: str) -> str:
    return _NORM.sub("", text or "").upper()


def same_model(a: str, b: str) -> bool:
    x, y = norm_model(a), norm_model(b)
    return bool(x and y) and (x in y or y in x)


class Picked(BaseModel):
    samples: list = []
    dropped_models: list[str] = []  # ③으로 뺀 다른 제품 모델(근거·후보용)
    note: str = ""  # 행 나누기 필요 등 비고
    by_part: bool = False  # 부분품 행으로 골랐는지


def pick(
    samples: list, row_model: str, is_part: bool, part_lines: list[str], name_en: str
) -> Picked:
    """samples: model·part 속성이 있는 검체(SampleTest). 순서는 유지한다."""
    mine, others = [], []
    for s in samples:
        m = getattr(s, "model", "") or ""
        if m and row_model and not same_model(m, row_model):
            others.append(s)
        else:
            mine.append(s)
    dropped = sorted({s.model for s in others})
    if not mine:
        # 검체 모델이 하나도 행 모델과 안 맞으면 표기 차이(제품명 등)일 수 있어 막지 않는다.
        # 세트 행(영문명에 set)일 때만 '행 나누기 필요'(12/09 오류 증가 보고로 좁힘)
        if "set" in words(name_en) and len(dropped) > 1:
            return Picked(
                dropped_models=dropped,
                note="행 나누기 필요: 실적 검체가 다른 제품들 것 — 후보 " + ", ".join(dropped),
            )
        mine, dropped = list(samples), []
    if is_part and part_lines:
        key = set().union(*(words(x) for x in part_lines))
        hit = [s for s in mine if words(getattr(s, "part", "")) & key]
        if hit:
            return Picked(samples=hit, dropped_models=dropped, by_part=True)
        # 못 찾으면 막지 않고 예전처럼 모든 검체로 판정(메모만)
        return Picked(
            samples=mine,
            dropped_models=dropped,
            note="부분품 검체를 따로 찾지 못해 전체 검체로 판정",
        )
    return Picked(samples=mine, dropped_models=dropped)


def label_parts(results: list) -> str:
    """① 한 행 안 여러 부위 값이 다르면 '부위: 값 / 부위: 값'. 같으면 ''(기존 합치기 사용)."""
    vals = {r.value for r in results if r.value}
    if len(vals) <= 1:
        return ""
    out: list[str] = []
    for r in results:
        if not r.value:
            continue
        label = (getattr(r, "part", "") or r.material).strip()
        item = f"{label}: {r.value}"
        if item not in out:
            out.append(item)
    return " / ".join(out)
