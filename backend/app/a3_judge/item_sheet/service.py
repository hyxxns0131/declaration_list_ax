"""품목사항 공개 함수: 미리보기·생성·다운로드. AI 없음. 담당: LSY [재사용] A3-5

- 고른 행이 한 신고건이 아니면 만들지 않고 이유를 돌려준다(check_one_declaration).
- 행 순서는 검역이력 표 순서. 첫 행 = 대표품목 Y.
- 파일 이름 `품목사항_<화주ID>_<B/L>_<날짜>.xlsx` (DESIGN 5장). 파일은 DATA_DIR/item_sheets/.
"""

import uuid
from datetime import date

from app.a3_judge.grouping.keys import row_key
from app.a3_judge.item_sheet.build import HEADERS, build_item_sheet
from app.a3_judge.item_sheet.period_rules import PeriodRules
from app.a3_judge.item_sheet.record_map import record_map
from app.a3_judge.item_sheet.validate import check_one_declaration
from app.a3_judge.item_sheet.writer import write_xlsx
from app.a4_settings.engine.service import get_rules
from app.core.config import get_settings
from app.core.errors import AppError
from app.core.schema.history import C_ARRIVAL, C_BL, C_RECORD, HistoryRow
from app.core.storage import local_db, work_db, work_db_more


def _rows(row_ids: list[str]) -> list[HistoryRow]:
    if not row_ids:
        raise AppError("invalid_input", "행을 골라 주세요.")
    got = work_db.get_rows(row_ids)
    if len(got) != len(set(row_ids)):
        raise AppError("not_found", "없는 행이 있습니다. 표를 새로 불러오세요.", 404)
    # 12/07: 신고건 안 순서(정렬 기준)를 먼저, 신고건에 없는 행은 표 순서
    sid = got[0].shipper_id
    table = {r.row_id: i for i, r in enumerate(work_db.list_rows(sid))}
    in_decl: dict[str, tuple[int, int]] = {}
    for di, d in enumerate(work_db_more.list_declarations(sid)):
        for pi, rid in enumerate(d.row_ids):
            in_decl.setdefault(rid, (di, pi))
    return sorted(got, key=lambda r: (*in_decl.get(r.row_id, (10**9, 0)), table.get(r.row_id, 0)))


def preview(row_ids: list[str], user_token: str | None = None) -> dict:
    rows = _rows(row_ids)
    shipper_id = rows[0].shipper_id
    # 고른 행의 규칙 기간 → 당시 규칙(12/04). 못 찾으면 지금 규칙으로 대신하지 않고 보류
    settings, hold = PeriodRules(shipper_id, user_token).for_rows(rows)
    reasons = check_one_declaration(rows, settings) if settings else [hold]
    sheet = build_item_sheet(rows)
    key = row_key(rows[0], settings or get_rules(shipper_id))  # 화면 표시용 키(보류여도 모양만)
    arrivals = sorted({r.text(C_ARRIVAL) for r in rows if r.text(C_ARRIVAL)})
    bls = sorted({r.text(C_BL) for r in rows if r.text(C_BL)})
    records = sorted({r.text(C_RECORD).split(" ")[0] for r in rows if r.text(C_RECORD)})
    return {
        "ok": not reasons,
        "reasons": reasons,
        "headers": [h for h, _ in HEADERS],
        "rows": sheet.rows,
        "row_ids": [r.row_id for r in rows],  # rows와 같은 순서(품목사항 칸 수정 → 그 행, 12/02)
        "warnings": sheet.warnings,
        "key": key.model_dump(),
        "arrival_date": arrivals[-1] if arrivals else None,
        "bl_count": len(bls),
        "bl_nos": bls,  # 품목사항 공통정보 B/L번호(필수기재, UNIPASS 매뉴얼 2020.8 Ⅰ-2) — 공통사항 칩(12/03)
        "record_nos": records,
        "record_map": record_map(rows),  # 실적 2개 이상일 때 실적별 품목(12/09)
        "missing_record_rows": [
            f"{r.text(C_BL)} {r.model}".strip() for r in rows if not r.text(C_RECORD)
        ],
    }


def create(row_ids: list[str], user_token: str | None = None) -> dict:
    info = preview(row_ids, user_token)
    if not info["ok"]:
        raise AppError("not_one_declaration", " / ".join(info["reasons"]), 400)
    rows = _rows(row_ids)
    shipper_id = rows[0].shipper_id
    data = write_xlsx(build_item_sheet(rows))
    bl = rows[0].text(C_BL) or "BL미상"
    filename = f"품목사항_{shipper_id}_{bl}_{date.today():%Y%m%d}.xlsx"
    file_id = uuid.uuid4().hex[:12]
    base = get_settings().data_path
    folder = base / "item_sheets"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{file_id}.xlsx"
    path.write_bytes(data)
    work_db_more.save_item_file(
        file_id, shipper_id, filename, path.relative_to(base).as_posix(), row_ids
    )
    local_db.audit("item_sheet", shipper_id, f"rows={len(row_ids)}")
    return {"file_id": file_id, "filename": filename, "warnings": info["warnings"]}


def file_path(file_id: str) -> tuple[str, str]:
    got = work_db_more.get_item_file(file_id)
    if not got:
        raise AppError("not_found", "파일이 없습니다.", 404)
    filename, rel = got
    return filename, str(get_settings().data_path / rel)
