"""품목사항 미리보기: 실적번호별로 어느 품목에 쓰였는지(12/09 LSY, 11/24 회의 기능 3 가이드 4-3). 순수 함수.

한 신고건에 실적번호가 2개 이상일 때만 만든다(1개면 빈 목록 → 화면에 안 나옴).
품목 이름: 모든 행에 모델명이 있으면 모델명, 하나라도 없으면 미리보기 표 행 번호('3번').
(담당자 결정 12/09: 모델명을 쓰는 화주는 모델명, 모델명이 없는 화주는 행 번호 — 화주 이름으로 나누지 않음)
"""

import re

from app.a2_registry.records.service import parse_record_cell
from app.core.schema.history import C_RECORD, HistoryRow


def row_record_nos(row: HistoryRow) -> list[str]:
    out: list[str] = []
    for part in re.split(r"[,/\n]", row.text(C_RECORD) or ""):
        no, _ = parse_record_cell(part.split(":")[-1])
        if no and no not in out:
            out.append(no)
    return out


def record_map(rows: list[HistoryRow]) -> list[dict]:
    by_model = all((r.model or "").strip() for r in rows)
    got: dict[str, list[str]] = {}
    for i, r in enumerate(rows, 1):
        label = r.model.strip() if by_model else f"{i}번"
        for no in row_record_nos(r):
            items = got.setdefault(no, [])
            if label not in items:
                items.append(label)
    if len(got) < 2:
        return []
    return [{"record_no": no, "items": items} for no, items in got.items()]
