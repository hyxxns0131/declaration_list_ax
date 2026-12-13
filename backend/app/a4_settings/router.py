"""영역 라우터 (화주 설정·규칙 엔진). 담당: JUJ

GET  /settings/rules                      규칙 목록(묶음·설명·기본값)
GET  /settings/shippers                   화주 목록(가명)
POST /settings/shippers                   화주 추가(통관고유부호 + 별칭, id 자동 생성, default.json 기본값) — A4-1 개편 11/26
POST /settings/shippers/check             추가 전 미리 검사(형식·중복). 본문으로 받고 부호는 되돌려주지 않음
GET  /settings/shippers/{id}              화주 설정(기본값과 합친 값, 기본과 다른 키)
PUT  /settings/shippers/{id}              저장(검증, 모르는 키 거절) → 규칙이 바뀌었으면 버전 기록(AGENTS 5-6). 기존 행은 재판단하지 않음(새 행부터 새 규칙, 12/03)
                                          버전 날짜는 저장 성공 시각으로 자동(회의 결정 12/05: 시작 시각·이전 버전 종료일, 수동 입력 없음)
POST /settings/shippers/{id}/dry-run      시험 실행(저장 없이 전/후)
DELETE /settings/shippers/{id}            화주 삭제(기본 A·B 불가, 백업으로 옮김) — HS 요청 11/25
GET  /settings/shippers/{id}/rule-versions          규칙 버전 목록(읽기 전용, AGENTS 5-6) — 12/03
GET  /settings/shippers/{id}/rule-versions/current  현재 보기: 지금 규칙 + 지금 결과물(저장 없음) — 12/03
GET  /settings/shippers/{id}/rule-versions/held/{key}  이 PC에 보관한 기록(시작일 미상·신규 화주, 읽기 전용) — 12/03
GET  /settings/shippers/{id}/rule-versions/{vid}    과거 버전 하나(기간·바뀐 설정·규칙·결과물, 읽기 전용) — 12/03
GET  /settings/shippers/{id}/unconfirmed       저장 전 경고: 확정(확인함·승인) 안 된 행 수 — 버전 기록엔 개수만 (HS 결정 12/04)
GET  /settings/shippers/{id}/rule-versions/{vid|current|held/{key}}/history.xlsx  검역이력 엑셀(파일 이름 = 버전 이름, 12/05)
POST /settings/shippers/{id}/rule-versions/{vid}/valid-to  마지막 날 수정 줄 추가(지우기·고치기 없음, HS 결정 12/04)
GET  /settings/shippers/{id}/drive-folder 드라이브 접수 폴더 자동 연결·안의 항목(가명·가린 이름만, ID 없음, 조회만) — 12/02
POST /settings/shippers/{id}/drive-folder/confirm 자료가 든 화주 폴더 사용 확인 → 같은 폴더일 때만 연결(토큰, ID 없음) — 12/11
GET  /settings/shippers/{id}/drive-folder/open-url [폴더 열기] 연결 폴더 열기 주소(주소에만 폴더 ID, 읽기만) — 12/09
POST /settings/shippers/{id}/drive-folder/base-folders 신규 화주 드라이브 준비 [다시 시도]: 화주명 폴더·기본 폴더 4개 중 없는 것만(연습 드라이브만) — 12/09·12/11
POST /settings/shippers/{id}/folder-search-check  자료 폴더 검색 기준 [검색 확인]: 저장된 기준의 실제 폴더 1개로 실제 검색(읽기만) — 12/07
POST /settings/shippers/{id}/reference-upload/inspect   파일 내용 확인(선적서류 종류·B/L 근거, PC 안에서만) — 12/10
POST /settings/shippers/{id}/reference-upload/classify  '자료 폴더 정리' 자동 분류(파일별 모델·실적·근거, Drive 안 봄) — 12/10
POST /settings/shippers/{id}/reference-upload/preview   묶음별 배치 경로 미리보기(Drive 읽기만) — 12/10
POST /settings/shippers/{id}/reference-upload           사본 저장(작업별 결과: 새로 업로드·이미 배치됨·실패·미처리) — 12/10
GET  /settings/shippers/{id}/reference-upload/progress  사본 저장 진행(실제 처리한 작업 수) — 12/10
POST /settings/shippers/{id}/first-docs             새 화주 첫 선적서류 → 드라이브 사본·판독·AI 설정 추천(onboarding, KHS) — 12/12
GET  /settings/shippers/{id}/first-setup            AI 추천(초록)·필수 질문 카드(onboarding, KHS) — 12/12
POST /settings/shippers/{id}/intake-download            [서류 다운로드 받기] 체크한 선적서류 파일 → 1개는 그대로·여러 개는 ZIP(읽기만) — 12/11
GET  /settings/shippers/{id}/intake-download/{file_id}  위에서 만든 파일 받기(한 번 받으면 지움) — 12/11
"""

import json
import logging
from datetime import date
from typing import Literal
from urllib.parse import quote

from fastapi import APIRouter, File, Form, Request, Response, UploadFile
from pydantic import BaseModel, ConfigDict, ValidationError
from pydantic import Field as PField

from app.a4_settings.drive_folders import (
    copy_upload,
    intake_download,
    reference_upload,
    shipping_upload,
)
from app.a4_settings.drive_folders import service as drive_folders
from app.a4_settings.dry_run.service import dry_run
from app.a4_settings.engine.service import view_rules
from app.a4_settings.folder_search_check import service as folder_check
from app.a4_settings.shippers import overrides, service, shared
from app.a4_settings.versions import service as versions
from app.core.errors import AppError

log = logging.getLogger(__name__)

router = APIRouter(prefix="/settings", tags=["settings"])


class NewShipper(BaseModel):
    """통관고유부호 + 화주명만 받는다(2차 기업 미팅 12/08: 별칭 → 화주명). 내부 id·가명·받는 서류는 서버가 정한다
    (옛 shipper_id·alias를 보내면 422)."""

    model_config = ConfigDict(extra="forbid")

    customs_code: str = ""
    shipper_name: str = ""


class SaveIn(BaseModel):
    settings: dict
    # 아직 고르지 않은 채로 둘 규칙 키(12/08, 새 화주). 없으면 보낸 키는 고른 것으로 본다
    unset: list[str] | None = None
    # (예전 화면 호환용, 쓰지 않음) 회의 결정 12/05: 종료일은 담당자가 적지 않고 변경 확정(저장 성공) 시점으로 자동 기록한다.
    # 예전 화면이 보내도 무시한다(오류로 막지 않음).
    valid_to: str | None = None


class DryRunIn(BaseModel):
    settings: dict = PField(default_factory=dict)
    bl_no: str | None = None


@router.get("/rules")
def rules() -> dict:
    return {"catalog": service.catalog(), "default": service.default()}


def _pull(request: Request) -> None:
    """화주 공유 표(Supabase, HS 결정 12/10)에서 다른 PC가 바꾼 화주·설정을 받아 온다(15초에 최대 1번).
    못 받아도 화면은 PC 사본으로 그대로 동작한다."""
    try:
        shared.pull(_token(request))
    except Exception:  # 받기 실패가 화면을 막지 않게
        log.warning("shared shippers pull failed", exc_info=True)


@router.get("/shippers")
def shippers(request: Request) -> list[dict]:
    _pull(request)
    return service.list_shippers()


@router.post("/shippers")
def create(body: NewShipper, request: Request) -> dict:
    """화주 등록 → 이어서 드라이브 준비(12/11). 드라이브가 실패해도 등록은 그대로 성공이고 drive_setup에 이유만 담는다
    (화면: '화주 등록 완료 / 드라이브 준비 실패', ⚙ 화주설정에서 [다시 시도])."""
    token = _token(request)
    _pull(
        request
    )  # 공유 표 상태(다른 PC 추가·삭제)를 사본에 먼저 맞춘 뒤 미리 검사와 같은 기준으로 판단한다
    checked = service.check_new_shipper(body.customs_code, body.shipper_name)
    if checked["code"]["reason"] == service.DELETED_SHARED:
        # 공유 표에 이 PC가 만든 같은 부호 화주가 살아 있음 → 공유 표 호출 전에 실제 이유로 알린다('다른 PC' 아님)
        raise AppError("deleted_not_synced", checked["code"]["message"], 409)
    try:
        out = shared.create(body.customs_code, body.shipper_name, token, service.RULES_DIR)
    except AppError as e:
        # 공유 표가 '이미 있음'이라고 하면(shared.create가 받기를 마친 뒤) 같은 기준으로 다시 보고 실제 이유를 고른다.
        # 이 PC에서 삭제한 화주의 부호면 그 이유로, 아니면 원래 문구('다른 PC에서 추가' — 이 PC 등록부에 없는 부호)
        if e.code == "exists":
            again = service.check_new_shipper(body.customs_code, body.shipper_name)
            if again["code"]["reason"] == service.DELETED_SHARED:
                raise AppError("deleted_not_synced", again["code"]["message"], 409) from None
        raise
    sid = str((out.get("settings") or {}).get("shipper_id") or "")
    out["drive_setup"] = drive_folders.prepare_drive(sid) if sid else None
    return out


@router.post("/shippers/check")
def check(body: NewShipper, request: Request) -> dict:
    _pull(request)  # 등록과 같은 기준: 공유 표 상태를 사본에 맞춘 뒤 판단(받기는 15초에 한 번만)
    return service.check_new_shipper(body.customs_code, body.shipper_name)


@router.get("/shippers/{shipper_id}")
def get(shipper_id: str, request: Request) -> dict:
    _pull(request)
    return service.get_shipper(shipper_id)


@router.put("/shippers/{shipper_id}")
def save(shipper_id: str, body: SaveIn, request: Request) -> dict:
    extra = {} if body.unset is None else {"unset": body.unset}  # 화면이 미설정 목록을 보낼 때만
    # 화주 공유 표(12/10): 불러온 뒤 다른 사람이 먼저 바꿨으면 저장하지 않고 409(받아 온 값으로 다시 보기)
    shared.check_before_save(shipper_id, _token(request))
    saved = service.save_shipper_tracked(shipper_id, body.settings, **extra)
    out = saved.out
    out["shared"] = shared.push_after_save(shipper_id, _token(request))
    # 버전 날짜 자동 기록(회의 결정 12/05): 규칙이 바뀐 저장이면 save_shipper_tracked가 새 rules_since(= 새 규칙 시작 시각,
    # 저장 성공 시각)를 남긴다. 끝난 이전 버전의 종료일 = 같은 변경 확정 시점의 날짜. 규칙이 안 바뀌면 기록하지 않는다.
    valid_to = auto_valid_to(shipper_id, saved.previous_rules_since)
    # 규칙 버전 기록(AGENTS 5-6): 지금 결과물(=끝난 기간의 마지막 결과물)로. 실패해도 설정 저장은 그대로 — 결과는 rule_version으로 안내
    token = _token(request)
    out["rule_version"] = versions.record_change(
        shipper_id,
        saved.before,
        saved.after,
        saved.previous_rules_since,
        token,
        valid_to,
        before_unset=saved.before_unset,
        after_unset=saved.after_unset,
    )
    # 규칙 버전 기준 확정(12/03): 새 규칙은 이 저장이 성공한 시각부터 새로 만드는 행에만 적용한다.
    # 저장 전에 있던 행은 모두 이전 규칙 기간의 행이므로 값·판단·신고건을 그대로 둔다(재계산하지 않음, final_value 유지).
    # (예전에는 여기서 rows_service.rebuild_all로 전체 재계산했다.)
    out["applies_to"] = "new_rows"
    return out


def auto_valid_to(shipper_id: str, previous_since: str | None) -> str:
    """끝난 버전의 종료일(YYYY-MM-DD) = 새 규칙 시작 시각(저장 성공 시각)의 날짜. 새 시작 시각이 없으면(규칙 안 바뀜) 오늘.
    같은 시각을 쓰므로 이전 버전 종료일 ≤ 새 버전 시작일이 늘 맞는다(시작일과 같은 날도 허용 — 표 check와 같음)."""
    since = (overrides.entry(shipper_id) or {}).get("rules_since")
    if since and since != previous_since:
        return str(since)[:10]
    return date.today().isoformat()


def _token(request: Request) -> str | None:
    """로그인 세션의 Supabase 토큰(고객사 자료·버전 기록용). core/auth가 request.state.session에 둔다."""
    return (getattr(request.state, "session", None) or {}).get("remote_token")


# 규칙 버전 보기(⑤, 읽기 전용): 과거 기록을 현재 설정·행에 쓰지 않는다
@router.get("/shippers/{shipper_id}/rule-versions")
def rule_versions_list(shipper_id: str, request: Request) -> dict:
    service.get_shipper(shipper_id)  # 화주 확인(없으면 404)
    return versions.list_view(shipper_id, _token(request))


@router.get("/shippers/{shipper_id}/rule-versions/current")
def rule_versions_current(shipper_id: str) -> dict:
    service.get_shipper(shipper_id)
    since = (overrides.entry(shipper_id) or {}).get("rules_since")
    return versions.current_view(
        shipper_id, view_rules(shipper_id), since
    )  # 보기 전용(미설정 = 빈 값)


@router.get("/shippers/{shipper_id}/rule-versions/held/{key}")
def rule_versions_held(shipper_id: str, key: str) -> dict:
    service.get_shipper(shipper_id)
    return versions.held_view(shipper_id, key)


XLSX_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def _xlsx(filename: str, data: bytes) -> Response:
    """파일 이름 = 화면의 버전 이름 + .xlsx(회의 결정 12/05)."""
    return Response(
        data,
        media_type=XLSX_TYPE,
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(filename)}"},
    )


# 검역이력 엑셀: 과거 버전은 그 기록에 보관된 결과물로만 만든다(지금 행을 다시 읽지 않음). {version_id}보다 먼저 둔다
@router.get("/shippers/{shipper_id}/rule-versions/current/history.xlsx")
def rule_versions_current_xlsx(shipper_id: str) -> Response:
    service.get_shipper(shipper_id)
    since = (overrides.entry(shipper_id) or {}).get("rules_since")
    return _xlsx(*versions.current_xlsx(shipper_id, view_rules(shipper_id), since))


@router.get("/shippers/{shipper_id}/rule-versions/held/{key}/history.xlsx")
def rule_versions_held_xlsx(shipper_id: str, key: str) -> Response:
    service.get_shipper(shipper_id)
    return _xlsx(*versions.held_xlsx(shipper_id, key))


@router.get("/shippers/{shipper_id}/rule-versions/{version_id}/history.xlsx")
def rule_versions_one_xlsx(shipper_id: str, version_id: int, request: Request) -> Response:
    service.get_shipper(shipper_id)
    return _xlsx(*versions.version_xlsx(shipper_id, version_id, _token(request)))


@router.get("/shippers/{shipper_id}/unconfirmed")
def unconfirmed(shipper_id: str) -> dict:
    service.get_shipper(shipper_id)
    return versions.unconfirmed(shipper_id)


class FixEndIn(BaseModel):
    valid_to: str


@router.post("/shippers/{shipper_id}/rule-versions/{version_id}/valid-to")
def rule_versions_fix_end(
    shipper_id: str, version_id: int, body: FixEndIn, request: Request
) -> dict:
    service.get_shipper(shipper_id)
    return versions.fix_end(shipper_id, version_id, body.valid_to, _token(request))


@router.get("/shippers/{shipper_id}/rule-versions/{version_id}")
def rule_versions_one(shipper_id: str, version_id: int, request: Request) -> dict:
    service.get_shipper(shipper_id)
    return versions.version_view(shipper_id, version_id, _token(request))


@router.get("/shippers/{shipper_id}/drive-folder")
def drive_folder(shipper_id: str) -> dict:
    return drive_folders.auto_folder(shipper_id)


class DriveFolderConfirmIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    token: str = PField(min_length=1, max_length=64)


@router.post("/shippers/{shipper_id}/drive-folder/confirm")
def drive_folder_confirm(shipper_id: str, body: DriveFolderConfirmIn) -> dict:
    """[이 폴더 연결](12/11): 자료가 든 화주 폴더(confirm_needed)를 담당자가 확인하면 연결한다. 토큰이 지금 찾은 폴더와
    같을 때만 연결하고(폴더가 바뀌었으면 confirm_changed), 폴더 ID만 저장한다. 과거 작업 DB 자료는 이어받지 않는다."""
    return drive_folders.auto_folder(shipper_id, confirm_token=body.token)


@router.get("/shippers/{shipper_id}/drive-folder/open-url")
def drive_folder_open_url(shipper_id: str) -> dict:
    """[폴더 열기]: 이 화주에 연결된 드라이브 폴더 열기 주소(주소에 폴더 ID 포함 — 이 응답만 예외, 새 탭 링크로만 씀)."""
    return drive_folders.open_url(shipper_id)


@router.post("/shippers/{shipper_id}/drive-folder/base-folders")
def drive_folder_base_folders(shipper_id: str) -> dict:
    """신규 화주 드라이브 준비 [다시 시도](12/11): 등록 때와 같은 prepare_drive — 화주명 폴더(없으면 만들고 연결) →
    기본 폴더 4개(선적서류·현품사진 및 한글표시 사항·결과물·처리완료) 중 없는 것만 → {state, reason, label, folder_created,
    created}. 이미 있는 것은 다시 쓰므로 여러 번 눌러도 중복되지 않는다. 기본 화주(A사·B사)는 not_applicable."""
    service.get_shipper(shipper_id)  # 없는 화주면 404
    return drive_folders.prepare_drive(shipper_id)


class IntakePick(BaseModel):
    model_config = ConfigDict(extra="forbid")
    key: str = PField(min_length=1, max_length=200)
    ref: str = PField(min_length=1, max_length=200)


class IntakeDownloadIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    files: list[IntakePick] = PField(min_length=1, max_length=intake_download.MAX_FILES)


@router.post("/shippers/{shipper_id}/intake-download")
def intake_download_prepare(shipper_id: str, body: IntakeDownloadIn) -> dict:
    """[서류 다운로드 받기](12/11): 이 화주 '선적서류' 안 접수 폴더(KHS 목록)에서 체크한 파일만 받아 둔다.
    PC 저장만 — 행 생성·가져옴 기록·드라이브 이동·삭제 없음."""
    service.get_shipper(shipper_id)  # 없는 화주면 404
    return intake_download.prepare(shipper_id, [p.model_dump() for p in body.files])


@router.get("/shippers/{shipper_id}/intake-download/{file_id}")
def intake_download_take(shipper_id: str, file_id: str) -> Response:
    name, data = intake_download.take(shipper_id, file_id)
    kind = "application/zip" if name.lower().endswith(".zip") else "application/octet-stream"
    return Response(
        data,
        media_type=kind,
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(name)}"},
    )


class ReferenceItem(BaseModel):
    """'자료 폴더 정리' 파일 1개: 이름, JSON 내용(JSON만), 담당자 지정(모델·실적번호, 없으면 자동 분류).
    승인일은 받지 않는다(원본 JSON·등록 정보에서만, 12/10 HS)."""

    name: str
    text: str | None = None
    models: list[str] = []
    record: str = ""
    send: bool = True  # False = 이미 배치한 파일(분류 근거로만, 보내지 않음)
    sha256: str = ""  # JSON이 아닌 파일: 내용 확인(/inspect) 결과 키. 선적서류 판별에 쓴다(12/10)
    bl: str = ""  # 선적서류 B/L 담당자 지정(내용 근거와 다르면 받지 않음)
    # 다른 화주에 등록된 실적번호를 담당자가 확인함(12/11). 개발·프로토타입 모드에서만 경고로 바꾸고, 운영 모드는 무시(차단 유지)
    other_ok: bool = False
    # 배치 위치 직접 지정(12/11): ''=자동 · product=현품사진 및 한글표시 사항 · shipping=선적서류. 파일(묶음)마다.
    # 원본 내용과 반대면 place_force(담당자 재확인)가 있어야 받는다. 필수 정보·소유권·동명 충돌 검사는 그대로
    place: Literal["", "product", "shipping"] = ""
    place_force: bool = False


class ReferenceItems(BaseModel):
    items: list[ReferenceItem]
    # 단순 사본 저장 목적지(12/11 HS): product = 현품사진 및 한글표시 사항 · shipping = 선적서류. 있으면 고른 파일·폴더 전체를
    # 그 아래에 그대로 복사(copy_upload, 자동 분류·실적 검사 없음). 비어 있으면 예전 자동 분류 방식
    dest: Literal["", "product", "shipping"] = ""


def _upload_names(files: list[UploadFile], names: str) -> list[str]:
    """파일별 고른 이름. [폴더 선택](12/11)은 '폴더/…/파일' 경로를 names(JSON 목록, files와 같은 순서)로 따로 보낸다
    (multipart 파일 이름의 경로는 브라우저·서버마다 다르게 다뤄질 수 있어 쓰지 않음). 없으면 파일 이름."""
    if not names:
        return [f.filename or "" for f in files]
    try:
        got = json.loads(names)
    except ValueError:
        got = None
    if (
        not isinstance(got, list)
        or len(got) != len(files)
        or not all(isinstance(n, str) for n in got)
    ):
        raise AppError("invalid_files", "보낸 파일 이름 목록을 확인하세요.", 422)
    return got


@router.post("/shippers/{shipper_id}/reference-upload/inspect")
def inspect_reference_upload(
    shipper_id: str, files: list[UploadFile] = File(...), names: str = Form("")
) -> dict:
    """JSON이 아닌 파일 내용 확인(선적서류 종류·B/L 근거, PC 안에서만, AI·Drive 없음) → 파일별 {name, sha256, content_types}.
    본문 글자는 서버 메모리에만 두고 돌려주지 않는다. 분류·미리보기는 sha256로 이 결과를 쓴다(12/10).
    name = 고른 이름(폴더 선택이면 경로 포함), 내용 판별은 파일 이름(경로 뺌)으로."""
    service.get_shipper(shipper_id)
    out = []
    for f, name in zip(files, _upload_names(files, names), strict=True):
        base = name.rsplit("/", 1)[-1]
        got = shipping_upload.summary(base, shipping_upload.inspect_bytes(base, f.file.read()))
        out.append({**got, "name": name})
    return {"files": out}


@router.post("/shippers/{shipper_id}/reference-upload/classify")
def classify_reference_upload(shipper_id: str, body: ReferenceItems) -> dict:
    """자동 분류만(파일별 모델·실적·승인일·근거, 확인 필요). Drive를 보지 않는다(12/10)."""
    service.get_shipper(shipper_id)
    return reference_upload.classify_only(shipper_id, [i.model_dump() for i in body.items])


@router.post("/shippers/{shipper_id}/reference-upload/preview")
def preview_reference_upload(shipper_id: str, body: ReferenceItems) -> dict:
    """묶음별 배치 경로 미리보기(Drive 읽기만) + 저장에 쓸 key."""
    service.get_shipper(shipper_id)
    items = [i.model_dump() for i in body.items]
    if body.dest:
        return copy_upload.plan(shipper_id, body.dest, items)
    return reference_upload.plan(shipper_id, items)


@router.post("/shippers/{shipper_id}/reference-upload")
def save_reference_upload(
    shipper_id: str,
    files: list[UploadFile] = File(...),
    key: str = Form(...),
    items: str = Form(...),
    names: str = Form(""),
    dest: str = Form(""),
) -> dict:
    """미리보기와 같은 분류·경로일 때만(key) 사본 저장. dest가 있으면 그 목적지에 전체 단순 사본(copy_upload). items = 고른 파일 전체(JSON 글자, send·담당자 지정),
    files = send인 파일만."""
    service.get_shipper(shipper_id)
    try:
        parsed = ReferenceItems.model_validate({"items": json.loads(items), "dest": dest})
    except (ValueError, ValidationError):
        raise AppError("invalid_files", "보낸 파일 목록을 확인하세요.", 422) from None
    payloads = {n: f.file.read() for f, n in zip(files, _upload_names(files, names), strict=True)}
    if sorted(payloads) != sorted(i.name for i in parsed.items if i.send):
        raise AppError("invalid_files", "보낸 파일과 목록이 다릅니다.", 422)
    if parsed.dest:
        return copy_upload.plan(
            shipper_id,
            parsed.dest,
            [i.model_dump() for i in parsed.items],
            key=key,
            payloads=payloads,
        )
    return reference_upload.plan(
        shipper_id, [i.model_dump() for i in parsed.items], key=key, payloads=payloads
    )


@router.get("/shippers/{shipper_id}/reference-upload/progress")
def reference_upload_progress(shipper_id: str, key: str) -> dict:
    """'자료 폴더 정리' 사본 저장 진행 상태 {total, done, running}(실제 처리 개수, 12/10). 읽기만."""
    return reference_upload.progress(shipper_id, key)


@router.post("/shippers/{shipper_id}/folder-search-check")
def folder_search_check(shipper_id: str) -> dict:
    """저장된 '자료 폴더 검색 기준'으로 실제 드라이브 검색을 한 번 확인(읽기만, 폴더 1개). 화면 성공 문구는 이 결과로만."""
    service.get_shipper(shipper_id)  # 없는 화주면 404
    return folder_check.check(shipper_id)


@router.post("/shippers/{shipper_id}/dry-run")
def run(shipper_id: str, body: DryRunIn) -> dict:
    return dry_run(shipper_id, body.settings, body.bl_no)


@router.delete("/shippers/{shipper_id}")
def delete(shipper_id: str, request: Request) -> dict:
    out = service.delete_shipper(shipper_id)
    # 공유 표에도 삭제 표시(PM 요청 12/11): 다른 PC에서도 숨겨지게. 실패해도 이 PC 삭제는 끝난 상태
    try:
        out["shared"] = shared.push_delete(shipper_id, _token(request))
    except Exception as e:
        log.warning("shared shipper delete failed: %s", shipper_id)
        out["shared"] = {"status": "error", "message": getattr(e, "message", "공유 표 삭제 실패")}
    return out


# 새 화주 첫 선적서류·AI 설정 추천(HS 12/12, KHS) — 엔드포인트는 onboarding/router.py
from app.a4_settings.onboarding.router import router as onboarding_router  # noqa: E402

router.include_router(onboarding_router)
