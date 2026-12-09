"""검역이력 행 처리 공개 함수: 업로드 → 판독 → 행 → 판단 → 대조 → 가격 → 신고건. 담당: KHS A1-1~A1-7

다른 영역(A2 등록 후 재계산, A4 시험 실행)은 이 파일의 함수만 부른다.
재실행 규칙(AGENTS 3장): 앞 단계가 바뀌면 뒤 단계를 다시 계산한다. final_value와 승인 행은 건드리지 않는다.
"""

import re
import uuid
from datetime import date
from pathlib import Path

from app.a0_reader.classify.service import classify_by_name
from app.a0_reader.extract.service import extract_documents, mark_reference_invoices
from app.a1_history.arrival.service import apply_cargo, fill_empty
from app.a1_history.crosscheck.ai_check import analyze as analyze_with_ai
from app.a1_history.crosscheck.service import (
    apply_flags,
    arrival_check,
    crosscheck_row,
    mark_resolved,
    merge_ai,
)
from app.a1_history.groups.service import recompute  # 자동 묶기 + 사람이 정한 신고건(HS 11/30)
from app.a1_history.missing.service import DOC_LABELS, is_mark, missing_docs
from app.a1_history.price.service import fill_prices
from app.a1_history.rows.build import build_rows, find_bl, merge_with_existing
from app.a1_history.rows.names import apply_name_style
from app.a3_judge.pipeline.service import judge_rows
from app.a4_settings.engine.service import current_rules_since, get_rules, split_by_period
from app.core.config import get_settings
from app.core.errors import AppError
from app.core.masking import all_names
from app.core.schema.document import ParsedDocument
from app.core.schema.fields import Evidence, Field
from app.core.schema.history import (
    C_APPROVAL,
    C_BL,
    C_CURRENCY,
    C_MAKER,
    C_MATERIAL,
    C_NAME_KO,
    C_PRICE,
    C_PRICE_USD,
    C_SPEC,
    COLOR_COLUMN,
    COLUMNS,
    HistoryRow,
)
from app.core.schema.shipper import ShipperSettings
from app.core.storage import drive, google_auth, local_db, work_db, work_db_more
from app.core.unipass.client import get_cargo

W_MULTI_BL = "한 폴더에 B/L이 여러 개입니다 — 폴더를 나눠 올려 주세요(확인 필요)"
COMPUTED = {C_PRICE_USD, "USD 환율", "CI 통화 환율"}  # 계산 칸: 직접 입력 금지
REJUDGE_COLS = {C_MATERIAL, C_MAKER, C_SPEC, C_NAME_KO, COLOR_COLUMN}
W_OLD_PERIOD = (
    "이전 규칙 기간의 행이 있는 선적 건이라 새 규칙으로 행을 다시 만들지 않았습니다"
    " — 서류는 저장됐고 기존 행의 값·판단·신고건은 그대로입니다(AGENTS 5-6)"
)


def old_period_rows(shipper_id: str, rows: list[HistoryRow]) -> list[HistoryRow]:
    """서류에서 만든 행 중 이전 규칙 기간의 행. 있으면 그 선적 건은 새 규칙으로 다시 만들지 않는다
    (JUJ 요청 ② 12/04). 직접 추가한 행은 서류로 다시 만들지 않으므로 보지 않는다."""
    _cur, old = split_by_period(shipper_id, [r for r in rows if not r.manual])
    return old


def _latest_by_type(docs: list[ParsedDocument]) -> list[ParsedDocument]:
    """같은 B/L 재업로드: 서류 종류마다 가장 최근 것만(사진·라벨은 모두)."""
    latest: dict[str, ParsedDocument] = {}
    extra: list[ParsedDocument] = []
    for d in docs:
        if d.doc_type in ("PHOTO", "LABEL", "OTHER"):
            extra.append(d)
        else:
            latest[d.doc_type] = d
    return [*latest.values(), *extra]


def _safe(name: str) -> str:
    return re.sub(r"[\\/:*?\"<>|]", "_", name)


def preview(filenames: list[str], shipper_id: str) -> dict:
    """올리기 전: 파일 이름으로 서류 종류 미리 보기, 화주 필요 서류(DESIGN 3-1-1)."""
    settings = get_rules(shipper_id)
    kinds = [{"filename": f, "doc_type": classify_by_name(f)} for f in filenames]
    present = {k["doc_type"] for k in kinds if k["doc_type"]}
    return {
        "files": kinds,
        "required": [
            {"doc_type": d, "label": DOC_LABELS.get(d, d), "present": d in present}
            for d in settings.required_docs
        ],
        "missing": missing_docs(present, list(settings.required_docs)),
    }


def _bl_label(rows: list[HistoryRow], bl: str) -> str:
    models = [r.model for r in rows if r.model and not r.is_part]
    return f"{bl} {models[0]} 외" if models else bl


def _save_reference_invoices(docs: list[ParsedDocument]) -> None:
    """인보이스가 여러 장이면 패킹리스트와 번호가 같은 것만 CI로, 나머지는 참고 인보이스로 저장(HS 11/30)."""
    for d in mark_reference_invoices(docs):
        got = work_db.get_document(d.doc_id)
        if got:
            work_db.save_document(d, got[1], got[2])


def process_upload(
    shipper_id: str,
    files: list[tuple[str, bytes]],
    folder_id: str | None = None,
    save_to_drive: bool = True,
) -> dict:
    """폴더 1개 = 선적서류 1건(RULES 11-1). 응답: 만든·고친 row_id, 서류별 판독 결과.
    folder_id를 주면 그 선적 건(폴더)에 서류를 더 올린다(화면 ① [이 건에 서류 더 올리기], HS 요청 11/27)."""
    if not files:
        raise AppError("invalid_input", "파일을 골라 주세요.")
    settings = get_rules(shipper_id)
    before: list[ParsedDocument] = []
    folder_bl = ""
    if folder_id:
        got = work_db_more.documents_for_folder(folder_id)
        if not got or any(d.shipper_id != shipper_id for d, *_ in got):
            raise AppError(
                "not_found", "그 선적 건을 찾지 못했습니다. 새로고침 후 다시 해 주세요.", 404
            )
        before = [d for d, *_ in got]
        folder_bl = got[0][3]
    else:
        folder_id = uuid.uuid4().hex[:12]
    base = get_settings().data_path
    folder = base / "uploads" / shipper_id / folder_id
    folder.mkdir(parents=True, exist_ok=True)
    mask = (
        all_names()
    )  # PC 전용 목록(DATA_DIR/mask_names.json)만. rules/*.json의 mask_names는 읽지 않는다

    docs: list[ParsedDocument] = []
    paths: dict[str, Path] = {}
    for filename, data in files:
        path = folder / _safe(filename)
        path.write_bytes(data)
        # 엑셀 한 파일에 CI·PL 시트가 같이 있으면 서류 여러 개(HS 11/26)
        for doc in extract_documents(path, filename, shipper_id, folder_id, mask):
            work_db.save_document(doc, filename, path.relative_to(base).as_posix())
            docs.append(doc)
            paths[doc.doc_id] = path

    warnings: list[str] = []
    folder_docs = before + docs  # 같은 폴더 = 같은 선적 건
    _save_reference_invoices(folder_docs)
    bls = {d.bl_no for d in folder_docs if d.bl_no}
    if len(bls) > 1:
        warnings.append(W_MULTI_BL)
    bl_no = folder_bl or find_bl(folder_docs)
    if bl_no:
        work_db_more.set_folder_bl(folder_id, bl_no)
    else:
        warnings.append("B/L 번호를 찾지 못함 — [확인 필요]")

    if bl_no:
        all_docs = _with_bl(
            _latest_by_type(work_db_more.documents_for_bl(shipper_id, bl_no)), bl_no
        )
    else:
        all_docs = _latest_by_type(folder_docs)
    orphans = _folder_orphan_rows(shipper_id, [d.doc_id for d in before])
    existing = (work_db.rows_by_bl(shipper_id, bl_no) if bl_no else []) + orphans
    if old_period_rows(shipper_id, existing):
        warnings.append(W_OLD_PERIOD)
    created, updated = rebuild_bl(shipper_id, bl_no, all_docs, existing)
    _drop_stale(orphans, set(created) | set(updated))

    drive_result = drive.status()
    if (
        save_to_drive and drive_result["ok"]
    ):  # 드라이브에서 가져온 서류는 드라이브에 다시 올리지 않는다
        rows = work_db.get_rows(created + updated)
        label = _bl_label(rows, bl_no) if bl_no else f"[확인 필요] {folder_id}"
        named = [(paths[d.doc_id], d.doc_id + "_" + paths[d.doc_id].name) for d in docs]
        # 12/10 HS 1순위: 연결된 화주 폴더 바로 아래 선적 건 폴더(a1_history/archive.save_shipment).
        # 접수 드라이브가 읽기 전용일 때만 예전 자리(쓰기 폴더/<화주ID>/<선적 건>)
        h = google_auth.headers()
        from app.a1_history.archive.service import save_shipment

        saved = (
            save_shipment(shipper_id, label, named, h)
            if h
            else {"ok": False, "legacy": False, "reason": "google_login_required"}
        )
        if saved.get("legacy"):
            for local, name in named:
                drive.upload(local, name, [shipper_id, label])
        drive_result = {**drive_result, "shipment": saved}
    local_db.audit("upload", shipper_id, f"bl={bl_no} files={len(files)}")
    return {
        "folder_id": folder_id,
        "bl_no": bl_no,
        "documents": [
            {
                "doc_id": d.doc_id,
                "doc_type": d.doc_type,
                "parser": d.parser,
                "warnings": d.warnings,
                "filename": paths[d.doc_id].name,
            }
            for d in docs
        ],
        "created": created,
        "updated": updated,
        "reupload": bool(existing),
        "missing_docs": missing_docs({d.doc_type for d in all_docs}, list(settings.required_docs)),
        "warnings": warnings,
        "drive": drive_result,
    }


def rebuild_bl(
    shipper_id: str, bl_no: str, docs: list[ParsedDocument], existing: list[HistoryRow]
) -> tuple[list[str], list[str]]:
    """서류 → 행 다시 만들기. 이전 규칙 기간 행이 있으면 만들지 않고 기존 행을 그대로 둔다
    (돌려주는 updated = 기존 행 id → 부르는 쪽이 그 행을 지우지 않는다). 이유는 old_period_rows로 확인한다."""
    if old_period_rows(shipper_id, existing):
        return [], [r.row_id for r in existing]
    settings = get_rules(shipper_id)
    cargo = get_cargo(bl_no) if bl_no else None
    new_rows = build_rows(shipper_id, docs, settings, cargo)
    existing = [r for r in existing if not r.manual]  # 직접 추가한 행은 서류 행과 짝짓지 않는다
    rows, created, updated = merge_with_existing(new_rows, existing)
    if any(
        r.model for r in rows
    ):  # 모델 행이 생기면 B/L만 있을 때 만든 빈 행은 지운다(LSY 요청 12/08)
        used = set(created) | set(updated)
        work_db_more.delete_rows(
            [o.row_id for o in existing if o.row_id not in used and _placeholder(o)]
        )
    for r in rows:
        if r.row_id in updated:
            old = next((o for o in existing if o.row_id == r.row_id), None)
            if old and _values(old) != _values(r):
                r.confirmed = False  # 서류 값이 바뀌면 확인함을 다시 받는다
        apply_cargo(r, cargo)
    history = work_db.list_rows(shipper_id)
    ids = {r.row_id for r in rows}
    merged_history = [h for h in history if h.row_id not in ids] + rows
    rows = judge_rows(shipper_id, rows, merged_history)
    apply_name_style(rows, settings)
    _finish(rows, docs, cargo.arrival_packages if cargo else "")
    work_db.save_rows(rows)
    recompute(shipper_id)
    return created, updated


def _placeholder(row: HistoryRow) -> bool:
    """B/L 서류만 있을 때 만든 빈 행: 모델 없음, 제품명 칸이 '○○ 자료 추가 필요' 표시뿐,
    담당자 확정 값·승인번호·확인함 없음, 직접 추가한 행 아님. 이런 행만 자동으로 지운다."""
    name = row.cells.get(C_NAME_KO)
    return (
        not row.model
        and not row.manual
        and not row.locked
        and not row.confirmed
        and name is not None
        and is_mark(name.ai_value)
        and all(c.final_value is None for c in row.cells.values())
    )


def simulate(
    shipper_id: str, docs: list[ParsedDocument], settings: ShipperSettings
) -> list[HistoryRow]:
    """저장하지 않고 서류 → 행 → 판단(A4 시험 실행). 같은 B/L의 기존 행은 이력에서 뺀다."""
    bl_no = find_bl(docs)
    cargo = get_cargo(bl_no) if bl_no else None
    rows = build_rows(shipper_id, docs, settings, cargo)
    for r in rows:
        apply_cargo(r, cargo)
    history = [h for h in work_db.list_rows(shipper_id) if h.text("B/L Number") != bl_no]
    rows = judge_rows(shipper_id, rows, history + rows, settings=settings, extra_docs=docs)
    apply_name_style(rows, settings)
    for r in rows:
        apply_flags(r, crosscheck_row(r, docs, rows))
        r.refresh_status()
    fill_prices(rows)
    return rows


def _values(row: HistoryRow) -> dict:
    return {k: c.ai_value for k, c in row.cells.items()}


def _finish(rows: list[HistoryRow], docs: list[ParsedDocument], arrival_packages: str) -> None:
    """대조 → 가격 → 상태. 저장은 하지 않는다."""
    bl_doc = next((d for d in reversed(docs) if d.doc_type == "BL"), None)
    # 코드 대조 → OpenAI 분석(선적 건 1번) → 둘 중 하나라도 다르면 불일치 → 불일치 칸 막기 (검역 리스트 탭 2단계)
    rows_items = [(r, crosscheck_row(r, docs, rows)) for r in rows]
    mask = all_names()
    ai = analyze_with_ai(rows_items, docs, mask)
    for r, items in rows_items:
        r.shipment_bl = r.shipment_key
        merge_ai(items, (ai or {}).get(r.row_id))
        mark_resolved(r, items, work_db_more.get_mismatches(r.row_id))
        apply_flags(r, items)
        arrival_check(r, bl_doc, arrival_packages)
        work_db_more.save_mismatches(r.row_id, items)
    fill_prices(rows)
    for r in rows:
        r.refresh_status()


def rebuild_all(shipper_id: str) -> dict:
    """설정 변경 뒤: B/L마다 서류에서 행을 다시 만든다(확정 값 유지). 서류에 더는 없는 행은
    사람이 고친 값이 없으면 지우고, 있으면 남겨서 비고에 '확인 필요'를 단다."""
    rows = work_db.list_rows(shipper_id)
    bls = sorted({r.shipment_key for r in rows if r.shipment_key})
    removed, kept, held = 0, 0, 0
    for bl in bls:
        existing = [r for r in rows if r.shipment_key == bl]
        if old_period_rows(shipper_id, existing):
            held += 1  # 이전 규칙 기간 선적 건은 그대로(JUJ 요청 ②)
            continue
        docs = _latest_by_type(work_db_more.documents_for_bl(shipper_id, bl))
        if not docs:
            continue
        created, updated = rebuild_bl(shipper_id, bl, docs, existing)
        live = set(created) | set(updated)
        for old in existing:
            if old.row_id in live or old.locked or old.manual:
                continue
            if any(c.final_value is not None for c in old.cells.values()):
                old.set_note("설정 변경", "바뀐 설정으로는 서류에 없는 행입니다 — 확인 필요")
                old.cells["비고"].flag = "need_check"
                old.refresh_status()
                work_db.save_rows([old])
                kept += 1
            else:
                work_db_more.delete_rows([old.row_id])
                removed += 1
    recompute(shipper_id)
    return {"bls": len(bls), "removed": removed, "kept": kept, "held": held}


def rejudge(shipper_id: str, row_ids: list[str] | None = None) -> int:
    """판단만 다시(A2 등록·설정 변경·칸 수정 뒤). 승인 행 제외.
    이전 규칙 기간 행도 제외한다 — 값·판단·상태를 그때 규칙의 결과로 둔다(AGENTS 5-6, JUJ 요청 ② 12/04).
    판단 근거(이력)로는 이전 기간 행도 그대로 읽는다."""
    history = work_db.list_rows(shipper_id)
    current, _old = split_by_period(shipper_id, history)
    targets = [r for r in current if not r.locked and (row_ids is None or r.row_id in row_ids)]
    if not targets:
        recompute(shipper_id)
        return 0
    judged = judge_rows(shipper_id, targets, history)
    apply_name_style(judged, get_rules(shipper_id))
    for r in judged:
        items = work_db_more.get_mismatches(r.row_id)
        apply_flags(r, items)
        r.refresh_status()
    fill_prices(judged)
    work_db.save_rows(judged)
    recompute(shipper_id)
    return len(judged)


def scan_inbox(shipper_id: str) -> dict:
    """드라이브 접수 폴더 자동 처리(화주 설정 inbox). {화주}/새 서류/의 B/L 폴더마다 서류 올리기와 같게 처리하고
    {화주}/가져옴/으로 옮긴다. 꺼져 있으면 하지 않고, 드라이브가 연결 안 됐으면 '드라이브 미연결'로 알린다."""
    if not getattr(get_rules(shipper_id), "inbox", False):
        return {
            "ok": False,
            "enabled": False,
            "reason": "기업 설정에서 '드라이브 접수 폴더 자동 처리'가 꺼져 있습니다.",
            "imported": [],
        }
    folders, why = drive.inbox_folders(shipper_id)
    if why:
        return {"ok": False, "enabled": True, "reason": why, "imported": []}
    imported = []
    for name, files in folders:
        out = process_upload(shipper_id, files)
        drive.move_folder([shipper_id, drive.INBOX_NEW, name], [shipper_id, drive.INBOX_DONE])
        imported.append(
            {
                "folder": name,
                "bl_no": out["bl_no"],
                "rows": len(out["created"]) + len(out["updated"]),
            }
        )
    local_db.audit("inbox_scan", shipper_id, f"folders={len(imported)}")
    return {"ok": True, "enabled": True, "reason": "", "imported": imported}


def refresh(shipper_id: str) -> dict:
    """새로고침: 유니패스(캐시 없이)·대조·가격·판단·신고건을 다시. 확정 값 유지(DESIGN 3-3).
    이전 규칙 기간 행(HS 결정 12/04 (가)): 기존 값은 바꾸지 않고 비어 있는 칸(반입일 등)만 유니패스 값으로 채운다.
    채운 칸은 filled_after_period에 남아 검역이력 시트에서 노란색으로 계속 보인다."""
    rows = work_db.list_rows(shipper_id)
    bls = sorted({r.shipment_key for r in rows if r.shipment_key})
    _cur, old_rows = split_by_period(shipper_id, [r for r in rows if not r.manual])
    old_ids = {r.row_id for r in old_rows}
    n, late = 0, 0
    for bl in bls:
        group = [r for r in rows if r.shipment_key == bl and not r.locked]
        if not group:
            continue
        cargo = get_cargo(bl, use_cache=False)
        old = [r for r in group if r.row_id in old_ids]
        group = [r for r in group if r.row_id not in old_ids]
        for r in old:
            if fill_empty(r, cargo):
                r.refresh_status()
                work_db.save_rows([r])
                late += 1
        if not group:
            continue
        for r in group:
            apply_cargo(r, cargo)
        docs = _latest_by_type(work_db_more.documents_for_bl(shipper_id, bl))
        _finish(group, docs, cargo.arrival_packages if cargo else "")
        work_db.save_rows(group)
        n += len(group)
    judged = rejudge(shipper_id)
    # 접수 폴더 자동 처리가 켜진 화주는 새로고침 때 드라이브 접수 폴더도 본다(로직 점검 반영 11/25)
    inbox = scan_inbox(shipper_id) if getattr(get_rules(shipper_id), "inbox", False) else None
    return {"rows": n, "judged": judged, "bls": len(bls), "inbox": inbox, "late_filled": late}


def patch_cell(
    row_id: str, column: str, value: object | None, memo: str | None, clear: bool = False
) -> HistoryRow:
    """담당자 수정 → final_value. 재질·제조사 등을 고치면 실적·신고건을 다시 계산(DESIGN 3-4)."""
    row = work_db.get_row(row_id)
    if not row:
        raise AppError("not_found", "행이 없습니다.", 404)
    if row.locked:
        raise AppError("locked", "승인 완료된 행은 고칠 수 없습니다.", 409)
    if column not in COLUMNS and column != COLOR_COLUMN:
        raise AppError("invalid_input", f"모르는 열: {column}")
    if column in COMPUTED and (value is not None or clear):
        raise AppError("computed", "가격(USD)은 계산 칸입니다. 가격(수출국)·환율을 고치세요.", 400)
    row.shipment_bl = row.shipment_key
    cell = row.cells.setdefault(column, Field())
    was_blank = cell.value is None or str(cell.value).strip() == ""
    if clear:
        cell.final_value = None
        cell.flag = "ok"
    elif value is not None:
        text = value.strip() if isinstance(value, str) else value
        cell.final_value = text if text != "" else None
        same = str(cell.ai_value) == str(cell.final_value)
        # 사람이 입력한 값(프로그램 값과 다르거나 빈 칸을 채움)은 주황 '사람이 고름·입력' + 근거 MANUAL
        cell.flag = "ok" if same or cell.final_value is None else "edited"
        if cell.final_value is not None:
            cell.evidence = [e for e in cell.evidence if e.source != "MANUAL"] + [
                Evidence(
                    source="MANUAL",
                    ref="edit",
                    note="MANUAL: 직접 입력" + (f" — {memo}" if memo else ""),
                )
            ]
    if memo is not None:
        if memo == "" and cell.flag in ("need_check", "mismatch"):
            cell.flag = "ok"  # 메모를 지우면 확인함(RULES 11-9)
        cell.memo = memo
    items = work_db_more.get_mismatches(row_id)
    for it in items:
        if it.get("cell") == column and it["different"]:
            it.pop("chosen", None)
            if cell.final_value is not None:
                it["chosen"] = {
                    "source": "manual",
                    "value": cell.final_value,
                    "memo": cell.memo,
                    "note": "MANUAL: 직접 입력",
                }
            it["status"] = "해결됨" if cell.final_value is not None else "불일치"
    apply_flags(row, items)
    work_db_more.save_mismatches(row_id, items)
    if column in (C_PRICE, C_CURRENCY):
        fill_prices([row])
    if column == C_APPROVAL and cell.value:
        row.status = "승인"
    # 이전 규칙 기간 행의 빈 칸을 담당자가 채움 → 기록 때 비어 있던 칸으로 남긴다(시트 노란색, HS 결정 12/04 (가))
    if was_blank and cell.value is not None and column not in row.filled_after_period:
        if not row.manual and split_by_period(row.shipper_id, [row])[1]:
            row.filled_after_period.append(column)
    row.refresh_status()
    work_db.save_rows([row])
    local_db.audit("edit", row_id, column)
    if column in REJUDGE_COLS or column == C_APPROVAL:
        rejudge(row.shipper_id, [row_id] if column != C_MATERIAL else None)
    else:
        recompute(row.shipper_id)
    got = work_db.get_row(row_id)
    assert got is not None
    return got


def confirm(row_id: str, on: bool) -> HistoryRow:
    row = work_db.get_row(row_id)
    if not row:
        raise AppError("not_found", "행이 없습니다.", 404)
    row.confirmed = on
    row.refresh_status()
    work_db.save_rows([row])
    recompute(row.shipper_id)
    local_db.audit("confirm" if on else "unconfirm", row_id)
    got = work_db.get_row(row_id)
    assert got is not None
    return got


def _model_docs_hint(row: HistoryRow) -> dict | None:
    """재질이 비어 '자료 추가 필요'인 새 모델: 드라이브 모델 폴더(현품사진 및 한글표시 사항/<모델>)에 무엇이 있는지
    (경로·파일 이름만). '필요한 것' 상자에서 어디 자료를 2번 탭에 올리면 되는지 알려 준다(HS 요청 12/01).
    드라이브를 못 읽으면 None — 판단에는 쓰지 않는다. LSY a3_judge.model_docs 공개 함수를 읽기만 한다.
    실적접수번호도 넘긴다: 실적번호 폴더를 쓰는 화주(자료 폴더 검색 기준 = 실적번호, JUJ 12/07)도 힌트가 나오게."""
    from app.core.schema.history import C_MATERIAL, C_RECORD

    cell = row.cells.get(C_MATERIAL)
    record = row.text(C_RECORD)
    if (
        not (row.model or record)
        or not cell
        or cell.flag != "need_input"
        or cell.final_value is not None
    ):
        return None
    try:
        from app.a3_judge.model_docs.service import find_model_docs

        got = find_model_docs(row.shipper_id, row.model, record)
    except Exception:  # noqa: BLE001 — 드라이브 미연결·오류여도 패널은 떠야 한다
        return None
    if not got.get("ok"):
        return None
    return {"path": got.get("path", ""), "files": [f.get("name", "") for f in got.get("files", [])]}


def review(row_id: str) -> dict:
    """검수 패널(DESIGN 4장): 서류별 값, 불일치·사람 수정 수, 원본 서류 목록."""
    row = work_db.get_row(row_id)
    if not row:
        raise AppError("not_found", "행이 없습니다.", 404)
    items = work_db_more.get_mismatches(row_id)
    docs = work_db.documents_by_ids(row.source_doc_ids)
    edited = [
        {"column": col, "sheet": c.final_value, "program": c.ai_value, "memo": c.memo}
        for col, c in row.cells.items()
        if c.flag == "edited"
    ]
    warnings = [
        {"column": col, "flag": c.flag, "memo": c.memo, "value": c.value}
        for col, c in row.cells.items()
        if c.flag in ("need_check", "need_input", "mismatch")
    ]
    files = []
    from app.a0_reader.sources import tags  # 서류 출처 표시(HS 요청 11/30)

    src = tags.doc_sources([d.doc_id for d in docs])
    for d in docs:
        got = work_db.get_document(d.doc_id)
        files.append(
            {
                "doc_id": d.doc_id,
                "doc_type": d.doc_type,
                "filename": got[1] if got else d.doc_id,
                "warnings": d.warnings,
                "source": src.get(d.doc_id, tags.UNKNOWN),
            }
        )
    # 1차 확인 화면: 서류별 읽은 값을 4묶음으로 나란히(HS 요청 12/01)
    from app.a1_history.review.panel import sections

    bl_rows = (
        [r for r in work_db.list_rows(row.shipper_id) if r.shipment_key == row.shipment_key]
        if row.shipment_key
        else [row]
    )
    return {
        "model_docs": _model_docs_hint(row),
        "sections": sections(row, _latest_by_type(docs), bl_rows, items),
        "row": row.model_dump(),
        "items": items,
        "mismatch_count": sum(1 for it in items if it.get("different")),
        "edited_count": len(edited),
        "edited": edited,
        "warnings": warnings,
        "documents": files,
        "confirmed": row.confirmed,
    }


def badges(shipper_id: str) -> dict:
    rows = work_db.list_rows(shipper_id)
    decls = work_db_more.list_declarations(shipper_id)
    # 사람이 고를 것 = 서류끼리 다른 값만(SAMC 피드백 11/30). 행마다 [확인함]을 누르지 않아도 된다
    from app.a1_history.review.service import open_conflicts

    pick = open_conflicts(shipper_id)
    return {
        "to_pick": pick["items"],
        "to_pick_rows": len(pick["rows"]),
        "need_check": sum(1 for r in rows if r.needs_attention()),
        "in_progress": len(decls),
        "ready": sum(1 for r in rows if r.status == "신청 전"),
        "mismatch": len(pick["rows"]),  # 고를 것이 있는 행(②와 같은 기준, 11/30)
        "edited": sum(1 for r in rows if any(c.flag == "edited" for c in r.cells.values())),
        "approved": sum(1 for r in rows if r.locked),
        "total": len(rows),
        # 검역 리스트 탭 헤더 배지 (0단계, HS 요청 11/26)
        "need_input": sum(1 for r in rows if not r.locked and "need_input" in r.attention_flags()),
        # 예전 '검수 대기'(행마다 확인함). 이제는 고를 것이 있는 행 수와 같다(11/30)
        "review_waiting": len(pick["rows"]),
        "manual": sum(1 for r in rows if any(c.final_value is not None for c in r.cells.values())),
    }


def list_history(
    shipper_id: str, status: str | None = None, attention: bool = False
) -> list[HistoryRow]:
    rows = work_db.list_rows(shipper_id)
    if status:
        rows = [r for r in rows if r.status == status]
    if attention:
        rows = [r for r in rows if r.needs_attention()]
    return rows


def delete_row(row_id: str) -> HistoryRow:
    """행 삭제. 지운 행을 돌려준다(화면의 [되돌리기]가 그대로 다시 넣는다)."""
    row = work_db.get_row(row_id)
    if not row:
        raise AppError("not_found", "행이 없습니다.", 404)
    if row.locked:
        raise AppError("locked", "승인 완료된 행은 지울 수 없습니다.", 409)
    work_db_more.delete_rows([row_id])
    recompute(row.shipper_id)
    local_db.audit("delete_row", row_id)
    return row


def move_row(row_id: str, before_row_id: str | None) -> None:
    row = work_db.get_row(row_id)
    if not row:
        raise AppError("not_found", "행이 없습니다.", 404)
    work_db_more.move_row(row_id, before_row_id)
    recompute(row.shipper_id)


def archive_ready(shipper_id: str) -> dict:
    """처리완료 이동(A1-5): '자료 추가 필요' 칸이 하나도 없는 B/L(판정 조건 그대로). 드라이브 연동이 꺼져 있으면 목록만.
    12/09(사용자 승인): 도착은 기업 설정에 연결된 화주 폴더 안 '처리완료'(기존 '처리 완료'도 씀, a1_history/archive).
    옮기기 전에 결과물(검역이력 시트)을 먼저 저장하고, 실패하면 아무것도 옮기지 않는다(blocked).
    응답: ready·moved(이번에 옮김)·already(이미 처리완료에 있음)·skipped[{bl, status, reason}]·blocked·drive."""
    rows = work_db.list_rows(shipper_id)
    by_bl: dict[str, list[HistoryRow]] = {}
    for r in rows:
        if r.shipment_key:
            by_bl.setdefault(r.shipment_key, []).append(r)
    ready = [
        bl
        for bl, rs in by_bl.items()
        if not any(c.flag == "need_input" for r in rs for c in r.cells.values())
    ]
    st = drive.status()
    out: dict = {
        "ready": ready,
        "moved": [],
        "already": [],
        "skipped": [],
        "blocked": "",
        "drive": st,
        "today": date.today().isoformat(),
    }
    if not st["ok"] or not ready:
        return out
    write = drive.write_status()
    if not write["ok"]:
        return {**out, "blocked": write["reason"]}
    h = google_auth.headers()
    if not h:
        return {**out, "blocked": "구글 토큰 갱신 실패"}
    # 결과물 저장이 끝난 뒤에만 옮긴다(실패·예외면 옮기지 않음)
    from app.a3_judge.history_sheet.service import sync as save_history_sheet

    try:
        saved = save_history_sheet(shipper_id)
    except AppError as e:
        saved = {"ok": False, "reason": e.code}
    if not saved.get("ok"):
        return {**out, "blocked": f"결과물(검역이력 시트) 저장 실패: {saved.get('reason', '')}"}
    from app.a1_history.archive.service import ALREADY, MOVED, move_done

    for bl in ready:
        res = move_done(shipper_id, _bl_label(by_bl[bl], bl), h)
        if res["status"] == MOVED:
            out["moved"].append(bl)
        elif res["status"] == ALREADY:
            out["already"].append(bl)
        else:
            out["skipped"].append({"bl": bl, **res})
    return out


# ── 화면 ① 선적 건 정리 (HS 요청 11/27: 초보자도 쉽게) ─────────────────────
def _with_bl(docs: list[ParsedDocument], bl_no: str) -> list[ParsedDocument]:
    """폴더 B/L(담당자가 입력했거나 B/L 서류에서 찾은 번호)을 번호 없는 서류에 채운다."""
    return [d if d.bl_no else d.model_copy(update={"bl_no": bl_no}) for d in docs]


def _folder_orphan_rows(shipper_id: str, doc_ids: list[str]) -> list[HistoryRow]:
    """B/L 없이 만들어진 그 폴더의 행(번호를 넣거나 서류를 더 올리면 다시 만든다)."""
    ids = set(doc_ids)
    if not ids:
        return []
    return [
        r
        for r in work_db.list_rows(shipper_id)
        if not r.shipment_key and ids & set(r.source_doc_ids)
    ]


def _drop_stale(old: list[HistoryRow], kept: set[str]) -> None:
    """새로 만들면서 이어받지 못한 예전 행: 사람이 고친 값이 없으면 지우고, 있으면 남겨 두고 알린다."""
    gone, keep = [], []
    for r in old:
        if r.row_id in kept:
            continue
        if r.locked or any(c.final_value is not None for c in r.cells.values()):
            r.set_note("선적 건", "다시 만든 선적 건에 이어지지 않은 행 — 확인 필요")
            keep.append(r)
        else:
            gone.append(r.row_id)
    work_db_more.delete_rows(gone)
    if keep:
        work_db.save_rows(keep)


def normalize_bl(text: str) -> str:
    return re.sub(r"[^0-9A-Za-z]", "", text or "").upper()


def assign_folder_bl(shipper_id: str, folder_ids: list[str], bl_no: str) -> dict:
    """B/L 번호를 못 읽은 선적 건에 담당자가 번호를 넣는다 → 그 번호로 묶어 행을 다시 만든다.
    final_value(담당자 값)는 이어받는다(merge_with_existing). 같은 번호의 다른 선적 건이 있으면 합쳐진다."""
    bl = normalize_bl(bl_no)
    if len(bl) < 4:
        raise AppError("invalid_input", "B/L 번호를 4자 이상 넣어 주세요(영문·숫자).")
    doc_ids: list[str] = []
    for fid in folder_ids:
        got = work_db_more.documents_for_folder(fid)
        if not got or any(d.shipper_id != shipper_id for d, *_ in got):
            raise AppError(
                "not_found", "그 선적 건을 찾지 못했습니다. 새로고침 후 다시 해 주세요.", 404
            )
        doc_ids += [d.doc_id for d, *_ in got]
        work_db_more.set_folder_bl(fid, bl)
    docs = _with_bl(_latest_by_type(work_db_more.documents_for_bl(shipper_id, bl)), bl)
    orphans = _folder_orphan_rows(shipper_id, doc_ids)
    existing = work_db.rows_by_bl(shipper_id, bl) + orphans
    held = W_OLD_PERIOD if old_period_rows(shipper_id, existing) else ""
    created, updated = rebuild_bl(shipper_id, bl, docs, existing)
    _drop_stale(orphans, set(created) | set(updated))
    local_db.audit("set_folder_bl", shipper_id, f"bl={bl} folders={len(folder_ids)}")
    return {"bl_no": bl, "created": created, "updated": updated, "held": held}


def delete_shipment(shipper_id: str, folder_ids: list[str]) -> dict:
    """선적 건(폴더) 삭제. 지우기 전에 서류·행을 DATA_DIR/deleted/에 JSON으로 백업한다(되살릴 수 있게).
    승인된 행이 있으면 지우지 않는다. 올린 원본 파일은 그대로 둔다."""
    import json
    import time

    docs: list[ParsedDocument] = []
    for fid in folder_ids:
        got = work_db_more.documents_for_folder(fid)
        if not got or any(d.shipper_id != shipper_id for d, *_ in got):
            raise AppError(
                "not_found", "그 선적 건을 찾지 못했습니다. 새로고침 후 다시 해 주세요.", 404
            )
        docs += [d for d, *_ in got]
    doc_ids = {d.doc_id for d in docs}
    rows = [r for r in work_db.list_rows(shipper_id) if doc_ids & set(r.source_doc_ids)]
    if any(r.locked for r in rows):
        raise AppError("locked", "승인된 행이 있는 선적 건은 지울 수 없습니다.", 409)
    backup_dir = get_settings().data_path / "deleted"
    backup_dir.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d_%H%M%S")
    path = backup_dir / f"{stamp}_{shipper_id}_{folder_ids[0]}.json"
    path.write_text(
        json.dumps(
            {
                "shipper_id": shipper_id,
                "folder_ids": folder_ids,
                "documents": work_db_more.document_rows_raw(sorted(doc_ids)),
                "rows": [r.model_dump(mode="json") for r in rows],
                "mismatches": {r.row_id: work_db_more.get_mismatches(r.row_id) for r in rows},
            },
            ensure_ascii=False,
            indent=1,
        ),
        encoding="utf-8",
    )
    work_db_more.delete_rows([r.row_id for r in rows])
    work_db_more.delete_documents(sorted(doc_ids))
    recompute(shipper_id)
    local_db.audit("delete_shipment", shipper_id, f"folders={len(folder_ids)} rows={len(rows)}")
    return {
        "deleted_documents": len(doc_ids),
        "deleted_rows": len(rows),
        "kept_human_values": sum(
            1 for r in rows for c in r.cells.values() if c.final_value is not None
        ),
        "backup": path.name,
    }


def reread_shipment(shipper_id: str, folder_ids: list[str]) -> dict:
    """[이 건 다시 읽기]: 올려 둔 원본 파일을 지금 판독 규칙으로 다시 읽는다(예전 판독이 틀렸을 때, HS 요청 11/27).
    같은 서류 번호(doc_id)를 이어 쓰고, 한 파일에서 서류가 더 나오면(CI·PL 시트) 새로 붙인다.
    그 뒤 폴더 B/L(입력했거나 서류에서 찾은 번호)로 행을 다시 만든다. final_value는 이어받는다."""
    base = get_settings().data_path
    mask = all_names()
    doc_ids: list[str] = []
    bl_no = ""
    fresh: list[ParsedDocument] = []
    for fid in folder_ids:
        got = work_db_more.documents_for_folder(fid)
        if not got or any(d.shipper_id != shipper_id for d, *_ in got):
            raise AppError(
                "not_found", "그 선적 건을 찾지 못했습니다. 새로고침 후 다시 해 주세요.", 404
            )
        bl_no = bl_no or got[0][3]
        seen: dict[str, list[str]] = {}
        for d, filename, file_path, _bl in got:
            doc_ids.append(d.doc_id)
            seen.setdefault(file_path, []).append(d.doc_id)
            seen[file_path].append(filename)
        for file_path, info in seen.items():
            ids, filename = [x for x in info[:-1] if x != info[-1]], info[-1]
            path = base / file_path
            if not path.exists():
                continue
            new_docs = extract_documents(path, filename, shipper_id, fid, mask)
            for i, nd in enumerate(new_docs):
                if i < len(ids):
                    nd = nd.model_copy(update={"doc_id": ids[i]})  # 같은 서류 번호 이어 쓰기
                work_db.save_document(nd, filename, file_path)
                fresh.append(nd)
            extra = ids[len(new_docs) :]
            work_db_more.delete_documents(extra)
    _save_reference_invoices(fresh)
    bl_no = bl_no or find_bl(fresh)
    for fid in folder_ids:
        if bl_no:
            work_db_more.set_folder_bl(fid, bl_no)
    if bl_no:
        docs = _with_bl(_latest_by_type(work_db_more.documents_for_bl(shipper_id, bl_no)), bl_no)
    else:
        docs = _latest_by_type(fresh)
    orphans = _folder_orphan_rows(shipper_id, doc_ids)
    existing = (work_db.rows_by_bl(shipper_id, bl_no) if bl_no else []) + orphans
    held = W_OLD_PERIOD if old_period_rows(shipper_id, existing) else ""
    created, updated = rebuild_bl(shipper_id, bl_no, docs, existing)
    _drop_stale(orphans, set(created) | set(updated))
    local_db.audit("reread_shipment", shipper_id, f"bl={bl_no} folders={len(folder_ids)}")
    return {
        "bl_no": bl_no,
        "documents": len(fresh),
        "created": created,
        "updated": updated,
        "held": held,
    }


# ── ③ 행 직접 추가 (HS 요청 11/27: "읽어내지 못한 건 내가 직접 적어서 추가") ─────────────────
def _require_rules(shipper_id: str) -> None:
    """화주 규칙이 모두 정해졌는지 행을 저장하기 전에 확인한다(미설정이면 SettingsIncomplete → 409).
    전에는 저장 뒤 recompute에서 409가 나 오류를 돌려주고도 행이 남았다(12/09 신규 화주 검증)."""
    from app.a4_settings.engine.service import get_rules

    get_rules(shipper_id)


def create_manual_row(shipper_id: str, bl_no: str, values: dict[str, object]) -> HistoryRow:
    """서류에 없던 품목을 담당자가 추가. 넣은 칸은 모두 final_value + 근거 MANUAL, 행에는 '직접 추가' 표시."""
    _require_rules(shipper_id)  # 저장 전에 확인: 규칙이 미완성이면 행을 남기지 않고 409(12/09)
    bl = normalize_bl(bl_no) if bl_no else ""
    row = HistoryRow(
        row_id=uuid.uuid4().hex[:12],
        shipper_id=shipper_id,
        manual=True,
        shipment_bl=bl,
        rule_since=current_rules_since(shipper_id),  # 지금 규칙 기간(AGENTS 5-6)
    )
    vals = {k: v for k, v in values.items() if v not in (None, "")}
    if bl:
        vals.setdefault(C_BL, bl)
    for col, v in vals.items():
        if col not in COLUMNS and col != COLOR_COLUMN:
            raise AppError("invalid_input", f"모르는 열: {col}")
        if col in COMPUTED:
            continue
        text = v.strip() if isinstance(v, str) else v
        row.cells[col] = Field(
            final_value=text,
            evidence=[Evidence(source="MANUAL", ref="manual_row", note="MANUAL: 직접 추가한 행")],
        )
    name = str(vals.get(C_NAME_KO, ""))
    m = re.search(r"\(([^)]+)\)\s*$", name)
    row.model = (m.group(1) if m else str(vals.get("모델", ""))).strip()
    row.set_note("직접 추가", "담당자가 직접 추가한 행")
    if C_PRICE in vals or C_CURRENCY in vals:
        fill_prices([row])
    row.refresh_status()
    work_db.save_rows([row])
    recompute(shipper_id)
    local_db.audit("manual_row", shipper_id, f"bl={bl}")
    return row


def restore_row(row: HistoryRow) -> HistoryRow:
    """[되돌리기]: 지운 행을 그대로 다시 넣는다(지울 때 돌려준 행 JSON)."""
    _require_rules(row.shipper_id)  # 저장 전에 확인(12/09)
    if work_db.get_row(row.row_id):
        raise AppError("conflict", "이미 있는 행입니다.", 409)
    work_db.save_rows([row])
    recompute(row.shipper_id)
    local_db.audit("restore_row", row.row_id)
    return row
