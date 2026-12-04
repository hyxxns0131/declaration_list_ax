"""규칙 버전 저장용 결과물 묶음(검역이력·품목사항). 담당: LSY [신규] (12/03 제안, PM 결정 전 준비)

기업 설정이 바뀔 때 '그 시점 결과물'을 함께 남기려고 만든다. 이 함수는 묶음(JSON으로 바꿀 수 있는 dict)만
돌려주고 어디에도 저장하지 않는다. 저장(Supabase·드라이브)과 부르는 시점은 PM(core)·JUJ(설정 저장) 쪽에서 정한다.
- 결과물만: 선적서류 원본·추출 글자는 넣지 않는다.
- 화주명은 가명(A사·B사)으로 바꾼다(검역이력 시트와 같은 alias_values).
- 검역이력 = 시트와 같은 값(확정 값 우선, 신고건 순서, 신고건 사이 빈 행).
- 품목사항 = 신고건마다 유니패스 양식 15칸 행(신고 가능 여부와 상관없이 지금 값 그대로).

쓰는 법: from app.a3_judge.snapshot.service import snapshot; data = snapshot("A")
"""

from datetime import datetime

from app.a3_judge.history_sheet.service import build_values
from app.a3_judge.item_sheet.alias_mask import alias_values, shipper_label
from app.a3_judge.item_sheet.build import FORM_HEADERS, build_item_sheet
from app.core.schema.declaration import Declaration
from app.core.schema.history import HistoryRow
from app.core.storage import work_db, work_db_more

SNAPSHOT_VERSION = 1  # 묶음 모양이 바뀌면 올린다


def is_final(row: HistoryRow) -> bool:
    """규칙 버전 기록에 넣는 행: 확인함 또는 승인(승인번호 있음). HS 결정 12/04 (가)."""
    return row.confirmed or row.locked


def unconfirmed(shipper_id: str) -> dict:
    """설정 저장 전 경고용: {count: 확정 안 된 행 수, total: 전체 행 수}. 저장은 하지 않는다."""
    rows = work_db.list_rows(shipper_id)
    return {"count": sum(1 for r in rows if not is_final(r)), "total": len(rows)}


def build_snapshot(
    shipper_id: str,
    rows: list[HistoryRow],
    decls: list[Declaration],
    at: str,
    only_final: bool = False,
) -> dict:
    """결과물 묶음(순수 함수). rows = 화주의 검역이력 행(표 순서), decls = 신고건(화면 순서).
    only_final=True(규칙 버전 기록, HS 결정 12/04 (가)): 확인함·승인 행만 넣고 나머지는 개수(counts.unconfirmed)만."""
    skipped = 0
    if only_final:
        skipped = sum(1 for r in rows if not is_final(r))
        rows = [r for r in rows if is_final(r)]
        keep = {r.row_id for r in rows}
        decls = [
            d.model_copy(update={"row_ids": [i for i in d.row_ids if i in keep]})
            for d in decls
            if any(i in keep for i in d.row_ids)
        ]
    history = build_values(shipper_id, rows, [d.row_ids for d in decls], at)
    by_id = {r.row_id: r for r in rows}
    order = {r.row_id: i for i, r in enumerate(rows)}
    items = []
    for no, d in enumerate(decls, start=1):
        part = sorted((by_id[i] for i in d.row_ids if i in by_id), key=lambda r: order[r.row_id])
        items.append(
            {
                "no": no,
                "declaration_id": d.declaration_id,
                "record_nos": list(d.record_nos),
                "rows": alias_values(build_item_sheet(part).rows) if part else [],
            }
        )
    return {
        "snapshot_version": SNAPSHOT_VERSION,
        "shipper": shipper_label(shipper_id),  # 표시 가명(새 화주도 'C사' 등, 12/03 JUJ 요청)
        "shipper_id": shipper_id,  # 내부 화주 id(가명과 구분)
        "at": at,
        "counts": {
            "rows": len(rows),
            "declarations": len(decls),
            **({"unconfirmed": skipped, "only_final": True} if only_final else {}),
        },
        "history": {"columns": history[1], "rows": alias_values(history[2:])},
        "item_sheet": {"columns": list(FORM_HEADERS), "declarations": items},
    }


def snapshot(shipper_id: str, only_final: bool = False) -> dict:
    """지금 로컬 DB의 결과물 묶음. 저장은 하지 않는다.
    only_final=True = 규칙 버전 기록용(확인함·승인 행만, HS 결정 12/04 (가)). 기본은 지금 보기용(전체)."""
    rows = work_db.list_rows(shipper_id)
    decls = work_db_more.list_declarations(shipper_id)
    at = datetime.now().strftime("%Y-%m-%d %H:%M")
    return build_snapshot(shipper_id, rows, decls, at, only_final=only_final)
