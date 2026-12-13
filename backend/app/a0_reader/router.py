"""영역 라우터 (서류 판독). 담당: KHS

POST /reader/preview   파일 이름 → 서류 종류 미리 보기 (DESIGN 3-1-1 "인식한 서류")
POST /reader/upload    서류 올리기 → 판독 → 검역이력 행까지 (응답: 만든·고친 row_id, 서류별 판별·경고)
GET  /reader/shipments?shipper_id=   선적 건 목록(B/L로 묶음)과 서류별 추출값·빠진 서류 (검역 리스트 탭 1단계)
PUT  /reader/shipments/bl           B/L 번호를 못 읽은 선적 건에 번호 직접 입력 → 그 번호로 묶어 행 다시 만들기
POST /reader/shipments/reread       선적 건 다시 읽기(저장된 원본을 지금 판독 규칙으로)
POST /reader/shipments/delete       선적 건 삭제(서류·행을 DATA_DIR/deleted/에 백업, 승인 행이 있으면 거부)
POST /reader/inbox/scan?shipper_id=  드라이브 접수 폴더에서 가져오기(화주 설정 inbox, 미연결이면 이유)
GET  /reader/sources                 가져올 곳 상태(DB·드라이브 연결 여부) — HS 요청 11/28
GET  /reader/db/shipments?shipper_id=&all=   DB(Supabase) 선적서류 폴더 목록(읽기만)
POST /reader/db/import               고른 DB 폴더 → 원본 받기 → 서류 올리기와 같은 처리(같은 파일은 건너뜀)
     ※ DB 둘은 READER_DB_IMPORT_ENABLED=false(기본)면 409 — 드라이브와 겹쳐서(HS 결정 11/30)
GET  /reader/drive/shipments?shipper_id=&all=  구글 드라이브 서류 폴더 목록(읽기만, 폴더를 만들지 않음)
POST /reader/drive/import            고른 드라이브 폴더 → 같은 처리
GET  /reader/documents/{doc_id}        판독 결과
GET  /reader/documents/{doc_id}/file   원본 보기(화주 정보를 가린 PDF 사본만, 못 가리면 403 원본 보기 제한)
"""

from fastapi import APIRouter, File, Form, Request, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel

from app.a0_reader.extract import viewer
from app.a0_reader.shipments import list_shipments
from app.a0_reader.sources import reload as drive_reload
from app.a0_reader.sources import service as sources
from app.a1_history.rows import service as rows_service
from app.core.config import get_settings
from app.core.errors import AppError
from app.core.schema.document import ParsedDocument
from app.core.storage import work_db

router = APIRouter(prefix="/reader", tags=["reader"])
MAX_FILE_MB = 30


class PreviewIn(BaseModel):
    shipper_id: str
    filenames: list[str]


@router.post("/preview")
def preview(body: PreviewIn) -> dict:
    return rows_service.preview(body.filenames, body.shipper_id)


@router.post("/upload")
async def upload(
    shipper_id: str = Form(...),
    files: list[UploadFile] = File(...),
    folder_id: str | None = Form(default=None),  # 주면 그 선적 건에 서류를 더 올린다
) -> dict:
    got: list[tuple[str, bytes]] = []
    for f in files:
        data = await f.read()
        if len(data) > MAX_FILE_MB * 1024 * 1024:
            raise AppError(
                "too_large", f"{f.filename}: {MAX_FILE_MB}MB를 넘는 파일은 올릴 수 없습니다."
            )
        got.append((f.filename or "file", data))
    # 같은 파일(sha256)은 어디서 들어왔든 한 번만(HS 결정 11/30 "서류는 중복되는게 있으면 안 돼")
    have = sources.already_imported(shipper_id, [d for _, d in got])
    dup = [n for n, d in got if sources.sha256(d) in have]
    got = [(n, d) for n, d in got if sources.sha256(d) not in have]
    if not got:
        raise AppError(
            "duplicate",
            f"이미 들어와 있는 서류입니다(같은 파일): {', '.join(dup)} — 새로 만들지 않았습니다.",
            409,
        )
    out = rows_service.process_upload(shipper_id, got, folder_id or None)
    out["skipped_duplicates"] = dup
    # 같은 파일을 DB·드라이브에서 또 가져와 선적 건이 겹치지 않게 기록(HS 요청 11/28)
    sources.record(
        shipper_id, "upload", [(f"{out['folder_id']}/{n}", d) for n, d in got], out["folder_id"]
    )
    return out


@router.get("/shipments")
def shipments(shipper_id: str) -> list[dict]:
    return list_shipments(shipper_id)


class ShipmentBlIn(BaseModel):
    shipper_id: str
    folder_ids: list[str]
    bl_no: str


class ShipmentDeleteIn(BaseModel):
    shipper_id: str
    folder_ids: list[str]


@router.put("/shipments/bl")
def shipment_bl(body: ShipmentBlIn) -> dict:
    return rows_service.assign_folder_bl(body.shipper_id, body.folder_ids, body.bl_no)


@router.post("/shipments/reread")
def shipment_reread(body: ShipmentDeleteIn) -> dict:
    """[이 건 다시 읽기]: 저장된 원본을 지금 판독 규칙으로 다시 읽고 행을 다시 만든다."""
    return rows_service.reread_shipment(body.shipper_id, body.folder_ids)


@router.post("/shipments/delete")
def shipment_delete(body: ShipmentDeleteIn) -> dict:
    return rows_service.delete_shipment(body.shipper_id, body.folder_ids)


@router.get("/documents/{doc_id}")
def document(doc_id: str) -> ParsedDocument:
    got = work_db.get_document(doc_id)
    if not got:
        raise AppError("not_found", "서류가 없습니다.", 404)
    return got[0]


@router.get("/documents/{doc_id}/file")
def document_file(doc_id: str) -> FileResponse:
    got = work_db.get_document(doc_id)
    if not got:
        raise AppError("not_found", "서류가 없습니다.", 404)
    _, filename, rel = got
    base = get_settings().data_path.resolve()
    path = (base / rel).resolve()
    if base not in path.parents or not path.exists():
        raise AppError("not_found", "원본 파일이 없습니다.", 404)
    # 원본은 화면에 그대로 보내지 않는다 — 화주 정보를 가린 사본(PDF)만(팀 규칙, HS 요청 11/30)
    safe = viewer.redacted_pdf(doc_id, path)
    return FileResponse(
        safe,
        media_type="application/pdf",
        filename=f"{doc_id}_가림.pdf",
        content_disposition_type="inline",
    )


@router.post("/inbox/scan")
def inbox_scan(shipper_id: str) -> dict:
    return rows_service.scan_inbox(shipper_id)


# ── 서류 가져오기: DB·구글 드라이브 (HS 요청 11/28) ──────────────────────
def _remote_token(request: Request) -> str | None:
    sess = getattr(request.state, "session", None) or {}
    return sess.get("remote_token")


class ImportIn(BaseModel):
    shipper_id: str
    keys: list[str]
    labels: dict[str, str] = {}


@router.get("/sources")
def sources_status(request: Request) -> dict:
    return sources.sources_status(_remote_token(request))


@router.get("/db/shipments")
def db_shipments(request: Request, shipper_id: str, all: bool = False) -> dict:  # noqa: A002
    return sources.db_shipments(shipper_id, _remote_token(request), all_shippers=all)


@router.post("/db/import")
def db_import(request: Request, body: ImportIn) -> dict:
    return sources.db_import(body.shipper_id, body.keys, _remote_token(request))


@router.get("/drive/shipments")
def drive_shipments(shipper_id: str, all: bool = False, display: str = "") -> dict:  # noqa: A002
    return sources.drive_shipments(shipper_id, display, all_shippers=all)


@router.post("/drive/import")
def drive_import(body: ImportIn) -> dict:
    return sources.drive_import(body.shipper_id, body.keys, body.labels)


@router.get("/drive/reload")
def drive_reload_status(shipper_id: str) -> dict:
    """배포 서버가 드라이브 서류를 아직 다 안 읽었는지(HS 요청 12/13). 이 PC에서는 needed=false."""
    return drive_reload.status(shipper_id)


@router.post("/drive/reload")
def drive_reload_step(shipper_id: str) -> dict:
    """배포 서버: 드라이브 서류를 한 단계(실적 또는 처리완료 선적 건 1개) 읽는다. 화면이 끝날 때까지 다시 부른다."""
    return drive_reload.step(shipper_id)
