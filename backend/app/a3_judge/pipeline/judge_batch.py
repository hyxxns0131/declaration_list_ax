"""여러 행 판단(업로드·새로고침·설정 변경 후 재계산). 승인 행 제외. 담당: LSY

본품 행을 먼저 판단해, 같은 묶음의 부분품이 본품 결과를 이력처럼 쓸 수 있게 한다.
"""

from dataclasses import replace

from app.a3_judge.pipeline.context import JudgeContext
from app.a3_judge.pipeline.judge_row import judge_row
from app.a3_judge.spec_split import service as spec_split
from app.core.schema.history import HistoryRow


def judge_rows(targets: list[HistoryRow], ctx: JudgeContext) -> list[HistoryRow]:
    """targets를 판단해 같은 순서로 돌려준다. ctx.history = 그 화주의 전체 행(표 순서).
    세트 나누기(spec_split, 12/09)가 켜져 있으면 짝 행을 원래 행 바로 뒤에 붙여 돌려준다(저장은 호출한 쪽)."""
    on = spec_split.enabled(ctx)
    mains = [r for r in targets if not (on and r.parent_row_id)]
    if (
        on
    ):  # 짝 행만 왔으면 원래 행을 다시 판단해 짝 행을 새로 만든다(짝 행 혼자 판단하면 또 나뉘므로)
        have = {r.row_id for r in mains}
        for r in targets:
            p = next((h for h in ctx.history if h.row_id == r.parent_row_id), None)
            if r.parent_row_id and p and p.row_id not in have and not p.locked:
                mains.append(p)
                have.add(p.row_id)
    for r in mains:  # 지난 나누기를 걷어 내고 판단(스위치를 꺼도 원래 모양으로)
        if not r.locked:
            spec_split.unsplit(r)
    done: dict[str, HistoryRow] = {}
    for r in sorted(mains, key=lambda x: x.is_part):  # 본품 먼저
        # 세트 짝 행은 이력으로 안 씀(같은 모델이라 원래 행이 짝 행의 구분·영문명을 베끼게 됨, 12/09)
        cur = [done.get(h.row_id, h) for h in ctx.history if not (on and h.parent_row_id)]
        done[r.row_id] = judge_row(r, replace(ctx, history=cur))
    if not on:
        return [done.get(r.row_id, r) for r in targets]
    out: list[HistoryRow] = []
    for r in mains:
        out.append(done[r.row_id])
        out += spec_split.split_row(done[r.row_id], ctx)
    # 원래 행이 더는 나뉘지 않으면(합치기·구분 하나) 남은 짝 행은 그대로 돌려준다 — 지우기는 담당자 결정
    made = {r.row_id for r in out}
    out += [r for r in targets if r.row_id not in made]
    return out
