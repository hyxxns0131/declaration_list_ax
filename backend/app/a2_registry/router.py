"""영역 라우터 (서류 등록·실적·만료 알림). 담당: KHS(12/04까지 YHS)

POST /registry/upload, POST /registry/upload/{upload_id}/commit
GET /registry/records, GET·PATCH /registry/records/{record_no}, POST /registry/records/{no}/approval
GET /registry/records/table · /records/xlsx, POST /registry/records/cells · /records/sheet-sync · /records/fill-blanks (실적 관리 엑셀처럼, 12/07)
GET /registry/alerts, GET /registry/alerts/preview, POST /registry/alerts/send
GET /registry/factories, PATCH /registry/factories/{code} (A2-5, factory_codes/router.py)
GET /registry/law-watch(/{seq}/summary), POST /registry/law-watch/{seq}/confirm (공전 개정 알림, HS 요청 12/08)
"""

from datetime import date
from urllib.parse import quote

from fastapi import APIRouter, File, Form, Request, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel
from pydantic import Field as PField

from app.a1_history.fill import service as fill_service
from app.a1_history.rows import service as rows_service
from app.a2_registry.alerts import service as alerts
from app.a2_registry.factory_codes.router import router as factory_codes_router
from app.a2_registry.law_watch import service as law_watch
from app.a2_registry.records import service as records
from app.a2_registry.records_sheet import fill as records_fill
from app.a2_registry.records_sheet import service as records_sheet
from app.a2_registry.upload import service as upload
from app.a3_judge.material.codes import load_known_names
from app.a4_settings.engine.service import get_rules
from app.core.errors import AppError
from app.core.schema.record import Record
from app.core.storage import drive, gmail
from app.core.storage import work_db_more as store
from app.core.unipass import client as unipass

router = APIRouter(prefix="/registry", tags=["registry"])
router.include_router(factory_codes_router)
DEFAULT_PREFIXES = ["2BB", "2BD", "2BH", "2CE", "2BC"]  # 기존 도구에서 확인된 통지번호 앞 글자


class CommitIn(BaseModel):
    edits: list[dict] = PField(default_factory=list)


class RecordPatch(BaseModel):
    changes: dict


class LawConfirmIn(BaseModel):
    on: bool = True


@router.get("/law-watch")
def law_watch_status(refresh: bool = False) -> dict:
    """기구 및 용기·포장 공전 개정 목록·확인 안 한 알림(법제처 API, 6시간마다 또는 refresh)."""
    return law_watch.status(refresh)


@router.get("/law-watch/{seq}/summary")
def law_watch_summary(seq: str) -> dict:
    """[?] 요약: 대상 재질·우리 재질·바뀐 기준·주요 내용(공전 API + 법제처, AI 없음)."""
    return law_watch.summary_for(seq)


@router.post("/law-watch/{seq}/confirm")
def law_watch_confirm(seq: str, body: LawConfirmIn) -> dict:
    return law_watch.confirm(seq, body.on)


@router.post("/upload")
async def upload_docs(shipper_id: str = Form(...), files: list[UploadFile] = File(...)) -> dict:
    got = [(f.filename or "file", await f.read()) for f in files]
    if not got:
        raise AppError("invalid_input", "파일을 골라 주세요.")
    body = upload.create_upload(shipper_id, got, load_known_names())
    body["drive"] = drive.status()
    return body


@router.post("/drive-item-codes")
def drive_item_codes(shipper_id: str, force: bool = False) -> dict:
    """선적서류 폴더 '수입신고서' PDF → 품목코드·업소번호 표(오래 걸려 따로, 12/04) → 다시 판단."""
    from app.a2_registry.drive_import.service import import_item_codes

    out = import_item_codes(shipper_id, force)
    if out.get("ok") and out.get("read"):
        out["rejudged"] = rows_service.rejudge(shipper_id)
    return out


@router.get("/drive-progress")
def drive_progress(shipper_id: str) -> dict:
    """드라이브 가져오기 진행 상황 {stage, done, total} — 화면 진행 바용(12/07). 진행 중이 아니면 stage=''."""
    from app.a2_registry.drive_import import progress

    return progress.get(shipper_id)


@router.post("/drive-import")
def drive_import(shipper_id: str, force: bool = False) -> dict:
    """드라이브 '현품 사진 및 라벨' 폴더의 수입신고서 JSON·시험성적서 → 등록 → 다시 판단(google-test 전용, 12/04)."""
    from app.a2_registry.drive_import.service import import_from_drive

    out = import_from_drive(shipper_id, load_known_names(), force)
    if out.get("ok") and out.get("new"):
        out["rejudged"] = rows_service.rejudge(shipper_id)
    return out


@router.post("/upload/{upload_id}/commit")
def commit(upload_id: str, body: CommitIn) -> dict:
    out = upload.commit_upload(upload_id, body.edits)
    # 등록하면 재질·제조사·실적 판단을 이 데이터로 다시 계산하고 '서류 등록 필요' 비고도 고친다(DESIGN 6장, AGENTS 4-6).
    # 지금 규칙 기간 행만, final_value 유지(AGENTS 5-6)
    out["rejudged"] = fill_service.fill(out["shipper_id"])["judged"]
    up = store.get_upload(upload_id) or {}
    out["drive"] = drive.status()
    # A2-4: 직접 올린 서류는 드라이브(연습용 쓰기 폴더)의 서류 접수/{화주}기업/현품 사진 및 라벨/{모델·실적번호}/에도 저장
    from app.a2_registry.drive_sync.service import save_upload

    out["drive_saved"] = save_upload(
        out["shipper_id"], up.get("candidates", []), records_dir(out["shipper_id"])
    )
    return out


def records_dir(shipper_id: str):
    from app.core.config import get_settings

    return get_settings().data_path / "registry" / shipper_id


def store_folder(shipper_id: str, c: dict) -> list[str]:
    """드라이브 폴더(RULES 11-1): {화주}/재질 시험성적서/, {화주}/현품사진 및 한글표시 사항/{모델}/"""
    if c.get("kind") == "시험성적서":
        return [shipper_id, "재질 시험성적서"]
    return [shipper_id, "현품사진 및 한글표시 사항", c.get("model") or "모델 미상"]


@router.get("/records")
def list_records(
    shipper_id: str | None = None, maker: str = "", model: str = "", status: str = ""
) -> list[Record]:
    recs = records.list_records(shipper_id, maker, model, status)
    rows = rows_service.list_history(shipper_id) if shipper_id else []
    return records.attach_uses(recs, rows)


@router.get("/overview")
def declarations_overview(shipper_id: str) -> list[dict]:
    """모델별 수입신고서 전부 + 연결된 실적번호(규칙 확인용, google-test 전용 12/04)."""
    from app.a2_registry.drive_import.service import declarations_overview as overview

    return overview(shipper_id)


@router.post("/link-rounds")
def link_rounds(shipper_id: str, force: bool = False) -> dict:
    """정밀실적마다 유니패스 차수 조회 → 같은 정밀검사에 같이 신고된 모델 연결(google-test 전용 12/04)."""
    from app.a2_registry.drive_import.rounds import link_round_models

    return link_round_models(shipper_id, force=force)


class ConfirmIn(BaseModel):
    shipper_id: str
    model: str
    record_no: str
    note: str = ""


@router.post("/overview/confirm")
def confirm_model_record(body: ConfirmIn) -> Record:
    """담당자가 고른 실적번호를 그 모델에 확정(google-test 전용 12/04). 다음부터 이 모델은 '실적 연결됨'."""
    from app.a2_registry.drive_import.manual_link import confirm

    rec = confirm(body.shipper_id, body.model, body.record_no, body.note)
    fill_service.fill(
        body.shipper_id
    )  # 확정한 실적으로 검역이력 다시 판단(12/05, 실적 수정과 같게)
    return rec


@router.delete("/overview/confirm")
def undo_model_record(shipper_id: str, model: str, record_no: str) -> Record:
    from app.a2_registry.drive_import.manual_link import undo

    rec = undo(shipper_id, model, record_no)
    fill_service.fill(shipper_id)  # 취소도 다시 판단(12/05)
    return rec


class CellIn(BaseModel):
    record_no: str
    column: str
    value: str = ""
    sample: int | None = None  # 모델 × 검체 행: 검체 번호(-1 = 검체 없음), HS 12/08
    model: str | None = None  # 모델 × 검체 행의 모델


class CellsIn(BaseModel):
    shipper_id: str
    cells: list[CellIn]


@router.get("/records/table")
def records_table(shipper_id: str) -> dict:
    """실적 관리 표(엑셀처럼): 머리글·행 값·고칠 수 있는 칸. 복사·xlsx·구글 시트와 같은 칸."""
    return records_sheet.table(shipper_id)


@router.get("/records/xlsx")
def records_xlsx(shipper_id: str) -> Response:
    filename, data = records_sheet.export_xlsx(shipper_id)
    return Response(
        data,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(filename)}"},
    )


@router.post("/records/cells")
def records_cells(body: CellsIn) -> dict:
    """표에서 고친 칸(붙여넣기 여러 칸 포함)을 한 번에 저장 → 검역이력 한 번 다시 판단.
    같은 실적의 여러 칸(검체 재질·색상 등)은 앞 칸을 고친 값 위에 차례로 쌓는다."""
    by_no: dict[str, list[CellIn]] = {}
    for c in body.cells:
        by_no.setdefault(c.record_no, []).append(c)
    for no, cells in by_no.items():
        got = store.get_record(no)
        if not got or got[1] != body.shipper_id:
            raise AppError("not_found", f"이 화주의 실적 {no}이(가) 없습니다.", 404)
        work, changes = got[0], {}
        for c in cells:
            ch = records_sheet.to_change(c.column, c.value, work, c.sample, c.model)
            work = work.model_copy(update=ch)
            changes.update(ch)
        records.update_record(no, changes)
    if by_no:
        fill_service.fill(body.shipper_id)
    return {"saved": len(by_no)}


@router.post("/records/fill-blanks")
def records_fill_blanks(shipper_id: str, request: Request) -> dict:
    """빈 검체 재질·부품·색상·신청일만 채운다(검역 이력 공유본 실적DB·화주 탭 → 검역이력 행 → 유니패스).
    있는 값은 덮지 않는다(HS 12/07)."""
    sess = getattr(request.state, "session", None) or {}
    return records_fill.fill_blanks(
        shipper_id, user_token=sess.get("remote_token"), known_materials=load_known_names()
    )


@router.post("/records/sheet-sync")
def records_sheet_sync(shipper_id: str) -> dict:
    """결과물 드라이브 '실적관리_{화주}사' 구글 시트와 양방향(HS 12/11): 시트에서 고친 칸을 먼저 저장한 뒤 매번 다시 쓴다."""
    return records_sheet.sync(shipper_id)


@router.get("/records/{record_no}")
def get_record(record_no: str) -> Record:
    return records.get_record(record_no)


@router.patch("/records/{record_no}")
def patch_record(record_no: str, body: RecordPatch) -> Record:
    rec = records.update_record(record_no, body.changes)
    got = store.get_record(record_no)
    if got and got[1]:
        fill_service.fill(got[1])
    return rec


@router.post("/records/{record_no}/approval")
def lookup_approval(record_no: str) -> Record:
    """유니패스 검사검역내역으로 승인일(검사/검역 결정일) 조회. live 모드에서만."""
    got = store.get_record(record_no)
    if not got:
        raise AppError("not_found", f"실적 {record_no}이(가) 없습니다.", 404)
    rec, sid = got
    prefixes = [r.ntfc_no[:3] for r, _ in store.list_records() if r.ntfc_no] + DEFAULT_PREFIXES
    info = unipass.find_approval(record_no, list(dict.fromkeys(prefixes)))
    if not info:
        raise AppError(
            "not_found", "유니패스에서 승인일을 찾지 못했습니다(live 모드·키 확인).", 404
        )
    rec.ntfc_no = info["ntfc"]
    rec.approved_on = info["approved"] or rec.approved_on
    rec.applied_on = info["applied"] or rec.applied_on
    rec.memo = f"유니패스 검사검역내역 {info['ntfc']} ({info.get('office', '')})"
    return records.save(rec, sid)


@router.get("/alerts")
def get_alerts(shipper_id: str | None = None, within_days: int | None = None) -> dict:
    items = alerts.expiring(shipper_id, within_days)
    ok, why = gmail.configured()
    return {
        "items": [a.model_dump() for a in items],
        # 이미 만료(12/04): 화면에만, 메일 없음
        "expired": [a.model_dump() for a in alerts.expired(shipper_id)],
        "summary": alerts.summary(items),
        "mail": {"ok": ok, "reason": why},
        "today": date.today().isoformat(),
    }


@router.get("/alerts/preview")
def preview(shipper_id: str | None = None) -> dict:
    items = [a for a in alerts.expiring(shipper_id) if not a.sent]
    label = get_rules(shipper_id).display_name if shipper_id else "전체"
    subject, body = alerts.mail_text(items, label)
    return {"subject": subject, "body": body, "count": len(items)}


@router.post("/alerts/send")
def send_alerts(shipper_id: str | None = None) -> dict:
    label = get_rules(shipper_id).display_name if shipper_id else "전체"
    return alerts.send(shipper_id, label)
