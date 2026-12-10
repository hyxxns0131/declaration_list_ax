"""세트 상품 재질 구분별 행 나누기(KHS 요청 12/09, B사 BABY RANGE 같은 경우). 담당: LSY

화주 설정 split_row_by_spec_class=true이고, 그 행 실적의 성적서 검체가 부위별로 재질 구분을 2개 이상 낼 때만
구분마다 한 행으로 나눈다. 첫 행 = 원래 행, 둘째 행부터 = 짝 행(parent_row_id = 원래 행 id, row_id = 원래-s2…).
- 같은 신고건·실적번호·B/L·모선·재질·색상(칸을 그대로 복사). 다른 것: 재질 구분, 영문 제품명 뒤 구성품(' - BOWL').
- 담당자 확정 값(재질 구분 칸 final_value)이 있거나 승인 행이면 나누지 않는다. 짝 행의 확정 값은 다시 만들 때도 지킨다.
- 담당자가 [하나로 합치기]를 고른 행(store)은 다시 나누지 않는다.
- 구성품마다 재질이 다르면 재질은 그대로 두고 '확인 필요'만(12/09 LSY 결정).
"""

import re

from app.a3_judge.pipeline.context import JudgeContext
from app.a3_judge.pipeline.evidence import ev
from app.a3_judge.spec_split import store
from app.core.schema.history import (
    C_CARTONS,
    C_NAME_EN,
    C_NET,
    C_PRICE,
    C_PRICE_USD,
    C_QTY,
    C_SPEC,
    HistoryRow,
)

SETTING_KEY = "split_row_by_spec_class"
TAG = "세트 나눔"
SUFFIX_SEP = " - "


def enabled(ctx: JudgeContext) -> bool:
    return bool(getattr(ctx.settings, SETTING_KEY, False))


def child_id(parent_id: str, n: int) -> str:
    return f"{parent_id}-s{n}"


def split_amounts(parent: HistoryRow, children: list[HistoryRow]) -> None:
    """수량·금액·중량 나누기 — 임시 규칙(KHS 12/09, SAMC 답 오면 이 함수만 고친다).
    입수·카톤 수 = 두 행 모두 세트 수(원래 값 그대로), 금액·순중량 = 첫 행에만, 짝 행은 0."""
    for ch in children:
        for col in (C_QTY, C_CARTONS):
            ch.set_ai(
                col, parent.val(col), [ev("RULE", TAG, "세트 나눔: 세트 수 그대로(임시 규칙)")]
            )
        for col in (C_PRICE, C_PRICE_USD, C_NET):
            ch.set_ai(
                col, 0, [ev("RULE", TAG, "세트 나눔: 첫 행에만 넣음(임시 규칙, SAMC 확인 필요)")]
            )


def _english(part: str) -> str:
    from app.a3_judge.pipeline.judge_row import PART_WORDS

    up = part.upper()
    for ko, en in PART_WORDS.items():
        hit = next((w for w in en if re.search(rf"\b{w}\b", up)), None)
        if hit:
            return hit  # 'MERINGUE BOWL' → BOWL
        if ko in part:
            return en[0]  # '볼' → BOWL
    return part.strip()


def _groups(pairs: list[tuple[str, str]]) -> list[tuple[str, list[str]]]:
    """[(구분, [부위…])] — 성적서에 나온 순서."""
    out: dict[str, list[str]] = {}
    for part, cond in pairs:
        names = out.setdefault(cond, [])
        en = _english(part) if part else ""
        if en and en not in names:
            names.append(en)
    return list(out.items())


def _base_name(text: str, suffixes: list[str]) -> str:
    """이미 붙인 ' - 구성품'은 떼고 원래 영문명만(다시 판단해도 두 번 붙지 않게)."""
    for s in suffixes:
        if s and text.endswith(SUFFIX_SEP + s):
            return text[: -len(SUFFIX_SEP + s)]
    return text


def _part_materials_differ(row: HistoryRow, ctx: JudgeContext) -> bool:
    from app.a3_judge.pipeline.judge_row import _row_record_nos

    mats: set[str] = set()
    for no in _row_record_nos(row, ctx):
        rec = next((r for r in ctx.records if r.record_no == no), None)
        mats |= {sp.material.strip() for sp in (rec.sample_parts if rec else []) if sp.material}
    return len(mats) > 1


def split_row(row: HistoryRow, ctx: JudgeContext) -> list[HistoryRow]:
    """판단이 끝난 원래 행 → 짝 행 목록(나누지 않으면 []). 원래 행의 재질 구분·영문명도 여기서 고친다."""
    from app.a3_judge.pipeline.judge_row import set_spec_parts

    if (
        not enabled(ctx)
        or row.locked
        or row.parent_row_id
        or store.is_off(row.shipper_id, row.row_id)
    ):
        return []
    spec = row.cells.get(C_SPEC)
    if not spec or spec.final_value is not None or " / " not in str(spec.ai_value or ""):
        return []  # 재질 구분이 'A / B'처럼 둘 이상 나온 행만(KHS 요청)
    groups = _groups(set_spec_parts(row, ctx))
    if len(groups) < 2:
        return []
    suffixes = ["·".join(n) for _, n in groups]
    base = _base_name(row.text(C_NAME_EN), suffixes)
    old = {h.row_id: h for h in ctx.history if h.parent_row_id == row.row_id}
    children: list[HistoryRow] = []
    for i, (cond, names) in enumerate(groups):
        target = row if i == 0 else row.model_copy(deep=True)
        if i:
            target.row_id = child_id(row.parent_row_id or row.row_id, i + 1)
            target.parent_row_id = row.row_id
            target.confirmed = False
            prev = old.get(target.row_id)
            if prev:  # 짝 행에 담당자가 고친 값은 그대로(AGENTS 0-5)
                for col, cell in prev.cells.items():
                    if cell.final_value is not None:
                        target.cells[col] = cell.model_copy(deep=True)
        suffix = "·".join(names)
        note = f"세트 나눔: 성적서 검체 {suffix} → {cond}"
        # 나눈 칸은 성적서 검체 그대로라 노란 확인 칸으로 두지 않음 — 확인은 비고 한 줄로(12/10 LSY: 칸마다 노랑이 너무 많음)
        target.set_ai(C_SPEC, cond, [ev("TEST_REPORT", TAG, note)], flag="ok", memo=note)
        if base:
            name_cell = target.cells.get(C_NAME_EN)
            if not (name_cell and name_cell.final_value is not None):
                target.set_ai(
                    C_NAME_EN,
                    f"{base}{SUFFIX_SEP}{suffix}" if suffix else base,
                    [ev("RULE", TAG, "세트 나눔: 영문명 뒤에 구성품")],
                    flag="ok",
                )
        warn = f"세트를 재질 구분별 {len(groups)}행으로 나눔"
        if _part_materials_differ(row, ctx):
            warn += " · 구성품마다 성적서 재질이 다름(재질은 그대로 둠)"
        target.set_note(TAG, warn)
        if i:
            children.append(target)
    split_amounts(row, children)
    for ch in children:
        ch.refresh_status()
    return children


def strip_suffix(text: str) -> str:
    """합치기 뒤 원래 영문명(마지막 ' - 대문자…' 한 번만 뗌)."""
    return re.sub(r" - [A-Z0-9·]+$", "", text or "")


def unsplit(row: HistoryRow) -> None:
    """판단 전에 지난 나누기를 걷어 낸다: 붙였던 ' - 구성품'·나눈 재질 구분·비고 줄.
    그다음 판단이 재질 구분을 처음부터 다시 정하고, 나눌 행이면 split_row가 다시 나눈다(늘 같은 결과)."""
    name = row.cells.get(C_NAME_EN)
    if name and name.final_value is None and any(e.ref == TAG for e in name.evidence):
        name.ai_value = strip_suffix(row.text(C_NAME_EN))
        name.evidence = [e for e in name.evidence if e.ref != TAG]
        name.flag, name.memo = "ok", ""
    spec = row.cells.get(C_SPEC)
    if spec and spec.final_value is None and any(e.ref == TAG for e in spec.evidence):
        spec.ai_value, spec.evidence, spec.flag, spec.memo = None, [], "ok", ""
    row.set_note(TAG, None)
