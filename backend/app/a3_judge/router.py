"""영역 라우터 (판단·신고건·품목사항). 담당: LSY

GET  /judge/{row_id}                  재질·실적·제조사 판단 근거와 후보 (DESIGN 5장 JudgeEvidence)
POST /judge/rejudge?shipper_id=       기업 설정 바꾼 뒤 재질·제조사·실적 다시 판단(확정 값 유지) — 11/28
POST /judge/declarations?shipper_id=  신고건 나누기 계산(저장하고 돌려준다)
GET  /judge/declarations?shipper_id=  저장된 신고건
POST /judge/item-sheet/preview        고른 행 → 한 신고건인지 + 품목사항 미리보기
POST /judge/item-sheet                품목사항 엑셀 생성 → file_id
GET  /judge/item-sheet/{file_id}      엑셀 다운로드
GET  /judge/item-sheet-groups?shipper_id=&group_by=   같은 품목끼리 묶음 (재질·제조업소·품목·실적번호) — HS 요청 11/26
GET  /judge/item-sheet/review?shipper_id=&declaration_ids=  검토용 전체 엑셀 1개(신고건 사이 빈 행, 막힌 건 포함) — 시연 피드백 11/27
POST /judge/item-sheet/bulk           전체 / 고른 신고건 / 고른 묶음 → ZIP(신고건마다 xlsx + 검토용 전체 + 제외됨.txt) file_id
GET  /judge/item-sheet/bulk/{file_id} ZIP 다운로드
POST /judge/item-sheet/google?shipper_id=&declaration_id=  신고건 1건 → 결과물 드라이브 구글 시트(같은 신고건은 덮어씀, 엑셀 받을 때 자동 12/01)
POST /judge/item-sheet/google-bulk     신고용 ZIP의 신고건들 → 구글 시트(덮어씀)
GET  /judge/{row_id}/label · POST /judge/{row_id}/label/read  라벨 읽기(재질 관련 값만 저장, 11/30)
POST /judge/history-sheet/checks?shipper_id=  시트 체크박스(A1) → 품목사항 만들기(12/04)
POST /judge/history-sheet/sync?shipper_id=  검역이력 → 결과물 드라이브 구글 시트(화주별 1개, 한 방향, 12/01)
GET  /judge/label-memory?shipper_id= · POST /judge/label-term/suggest · POST /judge/label-memory · DELETE /judge/label-memory  라벨 못 맞춘 표기: 전에 고른 값·AI 후보(누를 때만)·기억(추천만, 12/01)
GET  /judge/{row_id}/source?source=&ref=  재질 근거 카드 [자세히]: 근거 1건 원래 값(읽기만, 11/30)
POST /judge/report-items · DELETE /judge/report-items  성적서에 없는 시험 항목(비소 등) 담당자 입력 → 다시 판단(12/09)
POST /judge/spec-split/{row_id}/merge · /delete-set  세트 나눔 행 X: 하나로 합치기 / 세트 전체 지우기(12/09)
GET  /judge/{row_id}/model-docs       모델 자료(현품사진·라벨 엑셀·수입신고서.json) 목록 — 가린 이름·종류만, 원본 내려받기 없음(11/30)
"""

import logging
from urllib.parse import quote

from fastapi import APIRouter, Request
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel

from app.a3_judge.item_sheet import bulk as item_bulk
from app.a3_judge.item_sheet import service as item_sheet
from app.a3_judge.model_docs import service as model_docs
from app.a3_judge.pipeline.service import judge_detail
from app.a4_settings.engine.service import get_rules
from app.core.errors import AppError
from app.core.schema.declaration import Declaration
from app.core.schema.history import C_NAME_EN, C_RECORD
from app.core.storage import work_db, work_db_more

XLSX_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
router = APIRouter(prefix="/judge", tags=["judge"])
log = logging.getLogger(__name__)
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
ZIP = "application/zip"


class RowIds(BaseModel):
    row_ids: list[str]


class BulkIn(BaseModel):
    shipper_id: str
    declaration_ids: list[str] | None = None
    group_by: str | None = None  # material | factory | product | record
    groups: list[str] | None = None


def _token(request: Request) -> str | None:
    """요청 세션의 로그인 토큰 — 당시 규칙을 Supabase rule_versions에서 읽을 때(12/04, a0_reader와 같은 방식)."""
    sess = getattr(request.state, "session", None) or {}
    return sess.get("remote_token")


class BookIn(BaseModel):
    shipper_id: str
    groups: list[dict]  # [{declaration_id, row_ids}]


@router.post("/item-sheet/google-book")
def item_sheet_google_book(request: Request, body: BookIn) -> dict:
    """여러 신고건 → 구글 시트 파일 1개 + 신고건마다 탭(12/09 LSY). 실패해도 이유만."""
    from app.a3_judge.item_sheet.google_book import create_item_book

    try:
        return create_item_book(body.shipper_id, body.groups, _token(request))
    except AppError as e:
        return {"ok": False, "reason": e.message, "tabs": []}


@router.post("/item-sheet/google")
def item_sheet_google(
    request: Request, shipper_id: str, declaration_id: str, row_ids: str = ""
) -> dict:
    """신고건 1건 → 결과물 드라이브 구글 시트(같은 신고건은 덮어씀). 엑셀을 받을 때 화면이 뒤에서 부른다(12/01).
    로그인·폴더가 없거나 실패하면 이유만 돌려준다(엑셀 받기는 막지 않음)."""
    from app.a3_judge.item_sheet.google_sheet import create_item_sheet

    try:
        ids = [x for x in row_ids.split(",") if x.strip()]  # 체크한 행만(12/04), 비우면 신고건 전체
        return create_item_sheet(shipper_id, declaration_id, ids or None, _token(request))
    except AppError as e:
        return {"ok": False, "reason": e.message}


class GoogleBulkIn(BaseModel):
    shipper_id: str
    declaration_ids: list[str]


@router.post("/item-sheet/google-bulk")
def item_sheet_google_bulk(request: Request, body: GoogleBulkIn) -> dict:
    """신고용 ZIP을 받을 때: 들어간 신고건마다 구글 시트(덮어쓰기). 하나가 실패해도 나머지는 계속."""
    from app.a3_judge.item_sheet.google_sheet import create_item_sheets

    return create_item_sheets(body.shipper_id, body.declaration_ids, _token(request))


@router.post("/history-sheet/sync")
def history_sheet_sync(shipper_id: str) -> dict:
    """최종 확인 표(탭 4 › 품목사항 내려받기)에서 고친 뒤 버튼 없이 부른다(화면이 몇 초 모아서). 실패해도 로컬 값은 그대로, 이유만 돌려준다."""
    from app.a3_judge.history_sheet.service import sync

    try:
        return sync(shipper_id)
    except AppError as e:
        return {"ok": False, "reason": e.message}


@router.get("/history-sheet/link")
def history_sheet_link(shipper_id: str) -> dict:
    """이미 만든 검역이력 구글 시트 주소 + 최종 수정 시각(쓰지 않고 읽기만, 12/11 LSY)."""
    from app.a3_judge.history_sheet.service import sheet_link

    return sheet_link(shipper_id)


@router.get("/history-sheet/xlsx")
def history_sheet_xlsx(shipper_id: str) -> Response:
    """검토용 전체 엑셀: 검역이력 전체(LSY 12/11)."""
    from app.a3_judge.history_sheet.service import history_xlsx

    return Response(
        history_xlsx(shipper_id),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": 'attachment; filename="history.xlsx"'},
    )


@router.get("/history-sheet/deleted")
def history_sheet_deleted(shipper_id: str) -> dict:
    """구글 시트에서 지워 PC에 보관한 행(최근 것 먼저). 화면에는 모델·B/L·지운 시각만."""
    from app.a3_judge.history_sheet.two_way import deleted_rows
    from app.core.schema.history import C_BL, C_NAME_KO

    out = []
    for d in reversed(deleted_rows(shipper_id)):
        r = d.get("row") or {}
        cells = r.get("cells") or {}

        def val(col: str, cells: dict = cells) -> str:
            c = cells.get(col) or {}
            v = c.get("final_value") if c.get("final_value") is not None else c.get("ai_value")
            return "" if v is None else str(v)

        out.append(
            {
                "row_id": r.get("row_id"),
                "at": d.get("at", ""),
                "bl": val(C_BL),
                "name": val(C_NAME_KO),
            }
        )
    return {"rows": out}


@router.post("/history-sheet/deleted/{row_id}/restore")
def history_sheet_restore(shipper_id: str, row_id: str) -> dict:
    """시트에서 지운 행 되돌리기(LSY 12/11)."""
    from app.a3_judge.history_sheet.two_way import restore_deleted

    return restore_deleted(shipper_id, row_id)


@router.post("/history-sheet/checks")
def history_sheet_checks(shipper_id: str) -> dict:
    """화면이 몇 초마다 부른다(12/04 LSY): 시트 A1 체크 → 체크한 행으로 품목사항 시트 만들고 체크 풀기."""
    from app.a3_judge.history_sheet.service import process_checks

    try:
        return process_checks(shipper_id)
    except AppError as e:
        return {"ok": False, "reason": e.message}


class ReportItemIn(BaseModel):
    shipper_id: str
    record_no: str
    material: str
    item: str
    limit: float | None = None
    result: str = ""
    memo: str = ""


def _rejudge_now(shipper_id: str) -> int:
    from app.a1_history.rows.service import rejudge as rows_rejudge
    from app.a3_judge.pipeline import freshness

    n = rows_rejudge(shipper_id)
    freshness.remember(shipper_id)
    return n


@router.post("/report-items")
def report_item_put(body: ReportItemIn) -> dict:
    """성적서에 없던 항목을 담당자가 넣음 → 같은 실적을 쓰는 행 모두 다시 판단(확정 값 유지)."""
    from app.a3_judge.spec_class import manual_items

    if body.limit is None or not body.result.strip() or not body.item.strip():
        raise AppError("bad_request", "기준값·측정값을 모두 넣어 주세요", 400)
    manual_items.put(
        body.shipper_id,
        body.record_no,
        body.material,
        body.item.strip(),
        manual_items.ManualItem(limit=body.limit, result=body.result.strip(), memo=body.memo),
    )
    return {"saved": True, "rejudged": _rejudge_now(body.shipper_id)}


@router.delete("/report-items")
def report_item_delete(shipper_id: str, record_no: str, material: str, item: str) -> dict:
    """담당자가 넣은 보충값만 지움(성적서·탭 2 기록은 그대로)."""
    from app.a3_judge.spec_class import manual_items

    gone = manual_items.remove(shipper_id, record_no, material, item)
    return {"removed": gone, "rejudged": _rejudge_now(shipper_id) if gone else 0}


@router.post("/spec-split/{row_id}/merge")
def spec_split_merge(row_id: str) -> dict:
    from app.a3_judge.spec_split import actions

    return actions.merge(row_id)


@router.post("/spec-split/{row_id}/delete-set")
def spec_split_delete(row_id: str) -> dict:
    from app.a3_judge.spec_split import actions

    return actions.delete_set(row_id)


@router.post("/rejudge")
def rejudge(shipper_id: str, only_if_changed: bool = False) -> dict:
    """기업 설정(재질 근거 순서 등)을 바꾼 뒤 재질·제조사·실적 다시 판단 + 신고건 다시 묶기. 확정 값·승인 행 유지.
    설정 저장(기능 4)이 판단을 다시 부르지 않아서 탭 4에서 누른다(11/28)."""
    from app.a1_history.rows.service import rejudge as rows_rejudge
    from app.a3_judge.pipeline import freshness

    # 탭 4를 열 때: 행·등록·설정·라벨·날짜가 지난 판단 뒤와 같으면 건너뜀(12/01, 400행 약 2초 → 바로)
    if only_if_changed and freshness.unchanged(shipper_id):
        return {"rejudged": 0, "skipped": True}
    n = rows_rejudge(shipper_id)
    freshness.remember(shipper_id)
    return {"rejudged": n}


def _merge_old_sets(shipper_id: str) -> None:
    """세트 나누기가 꺼져 있으면 예전에 나눈 짝 행을 원래 행으로 합친다(SAMC 답 12/10, 12/11 LSY). 실패해도 화면은 계속."""
    from app.a3_judge.spec_split.actions import merge_leftovers

    try:
        merge_leftovers(shipper_id)
    except Exception:  # noqa: BLE001
        logging.getLogger(__name__).warning("merge old set rows failed: %s", shipper_id)


@router.post("/declarations")
def declarations(shipper_id: str) -> list[Declaration]:
    # 자동 묶기 + 담당자가 정한 신고건(KHS ③)을 함께 — 자동만 부르면 수동 조정이 화면에서 사라졌다(12/01)
    from app.a1_history.groups.service import recompute as with_manual

    _merge_old_sets(shipper_id)
    return with_manual(shipper_id)


@router.get("/declarations")
def saved_declarations(shipper_id: str) -> list[Declaration]:
    _merge_old_sets(shipper_id)
    return work_db_more.list_declarations(shipper_id)


class SavedIn(BaseModel):
    shipper_id: str
    declaration_id: str
    row_ids: list[str]


@router.get("/item-sheet/saved")
def item_sheet_saved(shipper_id: str) -> list[dict]:
    """한번 만든 품목사항 목록(새것부터, 12/07)."""
    from app.a3_judge.item_sheet import saved

    return saved.list_saved(shipper_id)


@router.post("/item-sheet/saved")
def item_sheet_save(body: SavedIn) -> dict:
    from app.a3_judge.item_sheet import saved

    return saved.save(body.shipper_id, body.declaration_id, body.row_ids)


@router.delete("/item-sheet/saved/{item_id}")
def item_sheet_saved_delete(item_id: str) -> dict:
    """목록에서만 지운다(검역이력·구글 시트는 그대로)."""
    from app.a3_judge.item_sheet import saved

    return {"ok": saved.delete(item_id)}


@router.post("/item-sheet/preview")
def item_sheet_preview(request: Request, body: RowIds) -> dict:
    return item_sheet.preview(body.row_ids, _token(request))


@router.post("/item-sheet")
def item_sheet_create(request: Request, body: RowIds) -> dict:
    return item_sheet.create(body.row_ids, _token(request))


@router.get("/item-sheet-groups")
def item_sheet_groups(shipper_id: str, group_by: str) -> list[dict]:
    return item_bulk.groups(shipper_id, group_by)


@router.post("/item-sheet/bulk")
def item_sheet_bulk(request: Request, body: BulkIn) -> dict:
    return item_bulk.export(
        body.shipper_id, body.declaration_ids, body.group_by, body.groups, _token(request)
    )


@router.get("/item-sheet/review")
def item_sheet_review(
    request: Request, shipper_id: str, declaration_ids: str = "", row_ids: str = ""
) -> Response:
    """검토용 전체 엑셀 1개(시트 1장, 신고건 사이 빈 행, 막힌 건도 이유와 함께). 신고용이 아님.
    declaration_ids: 쉼표로 여러 개(비우면 전체). row_ids: 쉼표로 여러 개면 그 행만(12/08)."""
    ids = [x for x in declaration_ids.split(",") if x.strip()]
    rows = [x for x in row_ids.split(",") if x.strip()]
    filename, data = item_bulk.review_export(shipper_id, ids or None, _token(request), rows or None)
    return Response(
        data,
        media_type=XLSX_TYPE,
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(filename)}"},
    )


@router.get("/item-sheet/bulk/{file_id}")
def item_sheet_bulk_download(file_id: str) -> FileResponse:
    filename, path = item_sheet.file_path(file_id)
    return FileResponse(path, filename=filename, media_type=ZIP)


@router.get("/item-sheet/{file_id}")
def item_sheet_download(file_id: str) -> FileResponse:
    filename, path = item_sheet.file_path(file_id)
    return FileResponse(path, filename=filename, media_type=XLSX)


@router.get("/{row_id}/label")
def row_label(row_id: str) -> dict:
    """저장된 라벨 읽기 결과(재질 관련 값만) + 지금 재질 칸·서류 제조사. 없으면 stored=None."""
    from app.a3_judge.label_read.store import load

    row = work_db.get_row(row_id)
    if not row:
        raise AppError("not_found", "행이 없습니다.", 404)
    try:
        saved = load(row.shipper_id, row.model)
        stored = _with_memory(row.shipper_id, saved.model_dump()) if saved else None
    except Exception as e:  # noqa: BLE001 — 빨간 '연결 안 됨' 대신 이유를 보여 준다(12/01)
        log.exception("label load failed")
        return {
            "ok": False,
            "reason": f"저장된 라벨 결과를 읽지 못했습니다({type(e).__name__})",
            "stored": None,
            **_label_context(row),
        }
    return {"stored": stored, **_label_context(row)}


def _with_memory(shipper_id: str, stored: dict) -> dict:
    """못 맞춘 표기에 담당자가 저장해 둔 값을 채워 보여 준다(12/01)."""
    from app.a3_judge.ai_material.learn import apply_memory

    terms = apply_memory(shipper_id, stored.get("terms") or [])
    stored = {**stored, "terms": terms}
    stored["code_names"] = sorted({t["code_name"] for t in terms if t.get("code_name")})
    stored["unknown"] = [
        t.get("raw", "") for t in terms if not t.get("code_name") and not t.get("covered")
    ]
    return stored


@router.post("/{row_id}/label/read")
def row_label_read(row_id: str) -> dict:
    """[라벨 읽기]: 모델 폴더 라벨을 서버 안에서 읽고(OCR은 Windows PC만) 재질 관련 값만 저장한 뒤 재판단.
    원본·사진·OCR 전체 글자·화주 정보는 돌려주지 않는다. 제조자는 저장하지 않고 이번 응답에만."""
    from app.a1_history.rows.service import rejudge as rows_rejudge
    from app.a3_judge.label_read.service import read_and_store

    row = work_db.get_row(row_id)
    if not row:
        raise AppError("not_found", "행이 없습니다.", 404)
    try:
        out = read_and_store(row.shipper_id, row.model, row.text(C_RECORD), row.text(C_NAME_EN))
    except Exception as e:  # noqa: BLE001
        # 읽다가 오류가 나면 화면에 '서버에 연결할 수 없습니다'(빨간 상자)만 떠서 원인을 모름(12/01 다른 PC) →
        # 오류 종류를 이유로 돌려준다(값·경로·화주 정보는 넣지 않음). 자세한 건 서버 창 로그
        log.exception("label read failed")
        out = {
            "ok": False,
            "reason": f"라벨을 읽다가 오류가 났습니다({type(e).__name__}) — 서버 창의 오류 내용을 확인하세요",
        }
    if out.get("ok"):
        rows_rejudge(row.shipper_id, [row_id])  # 라벨 경고(비고) 다시 계산
        row = work_db.get_row(row_id) or row
    else:  # 읽기에 실패해도 전에 저장한 결과는 그대로 보여 준다
        from app.a3_judge.label_read.store import load

        saved = load(row.shipper_id, row.model)
        out["stored"] = saved.model_dump() if saved else None
    if out.get("stored"):
        out["stored"] = _with_memory(row.shipper_id, out["stored"])
    return {**out, **_label_context(row)}


def _label_context(row) -> dict:
    """화면 비교용: 지금 재질 칸, 라벨 경고(비고), 서류 제조사."""
    from app.a3_judge.pipeline.judge_row import TAG_LABEL
    from app.core.schema.history import C_MAKER, C_MATERIAL

    note = row.text("비고")
    warn = next((ln for ln in note.splitlines() if TAG_LABEL in ln), "")
    return {
        "material_now": row.text(C_MATERIAL),
        "label_warning": warn,
        "maker_doc": row.text(C_MAKER),
    }


@router.get("/{row_id}/model-docs")
def row_model_docs(row_id: str) -> dict:
    """그 행 모델의 자료 폴더(서류 접수/{화주}/현품사진 및 한글표시 사항/{모델명}) 파일 목록. 읽기만.
    모델 폴더가 없으면 실적번호 폴더(B사, 12/02)."""
    row = work_db.get_row(row_id)
    if not row:
        raise AppError("not_found", "행이 없습니다.", 404)
    out = model_docs.find_model_docs(
        row.shipper_id, row.model, row.text(C_RECORD), row.text(C_NAME_EN)
    )
    # 화주 설정의 현품 사진 받는 방식(JUJ, 읽기만) — 'per_declaration'이면 폴더 자료는 예전 사진(참고)이라고 화면에 알림(12/03)
    out["photo_mode"] = str(getattr(get_rules(row.shipper_id), "photo_submission_mode", "") or "")
    return out


class DocPickIn(BaseModel):
    file_id: str
    keep: bool = True


@router.post("/{row_id}/model-docs/pick")
def pick_model_doc(row_id: str, body: DocPickIn) -> dict:
    """실적번호 폴더(B사)에서 담당자가 '이 모델 자료'로 고르기/빼기 — 파일 id만 PC 안에 기억(12/02)."""
    from app.a3_judge.model_docs import photo_memory

    row = work_db.get_row(row_id)
    if not row:
        raise AppError("not_found", "행이 없습니다.", 404)
    return {"chosen": photo_memory.toggle(row.shipper_id, row.model, body.file_id, body.keep)}


class TermIn(BaseModel):
    shipper_id: str
    term: str
    use_ai: bool = False


class MemoryIn(BaseModel):
    shipper_id: str
    term: str
    code_name: str = ""


@router.post("/label-term/suggest")
def label_term_suggest(body: TermIn) -> dict:
    """못 맞춘 라벨 표기 하나 → 후보(전에 고른 값, use_ai면 AI 후보). 재질 칸은 안 바꿈."""
    from app.a3_judge.ai_material.candidates import suggest

    return suggest(body.shipper_id, body.term.strip()[:60], body.use_ai)


@router.get("/material-names")
def material_names() -> list[str]:
    """공식 재질 코드명 목록(라벨 표기를 담당자가 직접 고를 때, 가나다 순)."""
    from app.a3_judge.material.codes import load_known_names

    return sorted(load_known_names())


@router.get("/label-memory")
def label_memory(shipper_id: str) -> list[dict]:
    from app.a3_judge.ai_material.learn import memory_list

    return memory_list(shipper_id)


@router.post("/label-memory")
def label_memory_save(body: MemoryIn) -> dict:
    """담당자가 고른 짝을 기억(다음에 '전에 고른 값' 후보로만). 공식 코드명만 받는다."""
    from app.a3_judge.ai_material.learn import remember
    from app.a3_judge.material.codes import load_known_names

    known = load_known_names()
    if known and body.code_name not in known:
        raise AppError("invalid_input", "공식 재질 코드명만 기억할 수 있습니다.")
    remember(body.shipper_id, body.term, body.code_name)
    return {"ok": True}


@router.delete("/label-memory")
def label_memory_forget(shipper_id: str, term: str) -> dict:
    from app.a3_judge.ai_material.learn import forget

    return {"ok": forget(shipper_id, term)}


class ProductLinkBody(BaseModel):
    key: str = ""  # 비우면 연결 해제


@router.get("/required-columns")
def required_columns() -> dict:
    """칸 경고 등급(12/08 LSY): 빨강 = 꼭 있어야 하는 칸(검역이력 필수 14칸, HS 결정 11/26), 노랑 = 그 밖의 칸.
    재질 구분은 재질이 4종(유리·도자기·법랑·옹기)일 때만 필수. 목록은 백엔드 한 곳(steps.REQUIRED_COLUMNS)."""
    from app.a1_history.rows.steps import REQUIRED_COLUMNS
    from app.a3_judge.spec_class.family import FAMILIES
    from app.core.schema.history import C_MATERIAL, C_SPEC

    return {
        "required": list(REQUIRED_COLUMNS),
        "spec_column": C_SPEC,
        "material_column": C_MATERIAL,
        "spec_families": list(FAMILIES),
    }


@router.get("/spec-options")
def spec_options(shipper_id: str = "") -> dict:
    """재질 구분 드롭다운 목록(12/07 LSY, JUJ 기업 설정 '실적별 재질 구분 고정'용).
    화주 설정 구분표(spec_class_table)가 있으면 그것, 없으면 공전 원문 표. '직접 입력'은 화면에서 둔다."""
    from app.a3_judge.spec_class import law_table

    table = getattr(get_rules(shipper_id), "spec_class_table", None) if shipper_id else None
    source = "기업 설정 구분표"
    if not (isinstance(table, dict) and table):
        table = law_table.law_spec_table()
        source = str(table.get("_source") or "") if table else ""
    return {"source": source, "options": law_table.spec_options(table or {})}


@router.get("/products")
def product_list(shipper_id: str) -> dict:
    """[근거] 창 '수입신고서 연결' 목록(탭 2 등록 자료). 12/04"""
    from app.a3_judge.product_link.service import load_links, product_choices

    return {"products": product_choices(shipper_id), "links": load_links(shipper_id)}


@router.post("/{row_id}/product-link")
def product_link(row_id: str, body: ProductLinkBody) -> dict:
    """행 모델 ↔ 수입신고서 연결 저장 후 같은 화주 다시 판단(확정 값 유지)."""
    from app.a1_history.rows import service as rows_service
    from app.a3_judge.product_link.service import save_link

    row = work_db.get_row(row_id)
    if not row:
        raise AppError("not_found", "행이 없습니다.", 404)
    if not row.model:
        raise AppError("bad_row", "모델(품목코드)이 없는 행은 연결할 수 없습니다.", 400)
    links = save_link(row.shipper_id, row.model, body.key)
    rows_service.rejudge(row.shipper_id)
    return {"ok": True, "links": links}


@router.get("/{row_id}/source")
def row_source(row_id: str, source: str, ref: str = "") -> dict:
    from app.a3_judge.source_detail.service import source_detail

    row = work_db.get_row(row_id)
    if not row:
        raise AppError("not_found", "행이 없습니다.", 404)
    return source_detail(row, source, ref)


@router.post("/{row_id}/factory-ai")
def judge_factory_ai(row_id: str) -> dict:
    """[AI로 주소 비교] 서류 제조사 주소 ↔ 등록 공장 주소(12/09). 참고 의견만, 칸은 안 바꿈."""
    from app.a3_judge.factory.ai_match import compare

    row = work_db.get_row(row_id)
    if not row:
        raise AppError("not_found", "행이 없습니다.", 404)
    maker = judge_detail(row, work_db.list_rows(row.shipper_id)).get("maker") or {}
    return compare(str(maker.get("address") or ""), list(maker.get("candidates") or []))


@router.get("/{row_id}")
def judge(row_id: str) -> dict:
    row = work_db.get_row(row_id)
    if not row:
        raise AppError("not_found", "행이 없습니다.", 404)
    detail = judge_detail(row, work_db.list_rows(row.shipper_id))
    return {"row_id": row_id, "model": row.model, "is_part": row.is_part, **detail}
