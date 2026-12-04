"""영역 라우터 (화주 설정·규칙 엔진). 담당: JUJ

GET  /settings/rules                      규칙 목록(묶음·설명·기본값)
GET  /settings/shippers                   화주 목록(가명)
POST /settings/shippers                   화주 추가(통관고유부호 + 별칭, id 자동 생성, default.json 기본값) — A4-1 개편 11/26
POST /settings/shippers/check             추가 전 미리 검사(형식·중복). 본문으로 받고 부호는 되돌려주지 않음
GET  /settings/shippers/{id}              화주 설정(기본값과 합친 값, 기본과 다른 키)
PUT  /settings/shippers/{id}              저장(검증, 모르는 키 거절) → 규칙이 바뀌었으면 버전 기록(AGENTS 5-6). 기존 행은 재판단하지 않음(새 행부터 새 규칙, 12/03)
POST /settings/shippers/{id}/dry-run      시험 실행(저장 없이 전/후)
DELETE /settings/shippers/{id}            화주 삭제(기본 A·B 불가, 백업으로 옮김) — HS 요청 11/25
GET  /settings/shippers/{id}/rule-versions          규칙 버전 목록(읽기 전용, AGENTS 5-6) — 12/03
GET  /settings/shippers/{id}/rule-versions/current  현재 보기: 지금 규칙 + 지금 결과물(저장 없음) — 12/03
GET  /settings/shippers/{id}/rule-versions/held/{key}  이 PC에 보관한 기록(시작일 미상·신규 화주, 읽기 전용) — 12/03
GET  /settings/shippers/{id}/rule-versions/{vid}    과거 버전 하나(기간·바뀐 설정·규칙·결과물, 읽기 전용) — 12/03
GET  /settings/shippers/{id}/unconfirmed       저장 전 경고: 확정(확인함·승인) 안 된 행 수 — 버전 기록엔 개수만 (HS 결정 12/04)
POST /settings/shippers/{id}/rule-versions/{vid}/valid-to  마지막 날 수정 줄 추가(지우기·고치기 없음, HS 결정 12/04)
POST /settings/shippers/{id}/rule-versions/held/{key}/valid-to  PC 보관 기록 마지막 날 수정 줄(이 PC에만, 보관 원본 그대로) — JUJ 12/04
GET  /settings/shippers/{id}/drive-folder 드라이브 접수 폴더 자동 연결·안의 항목(가명·가린 이름만, ID 없음, 조회만) — 12/02
"""

from datetime import date

from fastapi import APIRouter, Request
from pydantic import BaseModel, ConfigDict
from pydantic import Field as PField

from app.a4_settings.drive_folders import service as drive_folders
from app.a4_settings.dry_run.service import dry_run
from app.a4_settings.engine.service import get_rules
from app.a4_settings.shippers import overrides, service
from app.a4_settings.versions import service as versions
from app.core.errors import AppError

router = APIRouter(prefix="/settings", tags=["settings"])


class NewShipper(BaseModel):
    """통관고유부호 + 화주 별칭만 받는다. 내부 id·받는 서류는 받지 않는다(옛 shipper_id를 보내면 422)."""

    model_config = ConfigDict(extra="forbid")

    customs_code: str = ""
    alias: str = ""


class SaveIn(BaseModel):
    settings: dict
    # 지금 규칙 기간의 종료 날짜(YYYY-MM-DD, 담당자 입력, 비우면 미정). 규칙이 바뀌는 저장에서만 버전 기록에 들어간다.
    # 버전 표는 추가만 되므로 기록 뒤에는 고칠 수 없다 → 저장 전에 검사한다.
    valid_to: str | None = None


class DryRunIn(BaseModel):
    settings: dict = PField(default_factory=dict)
    bl_no: str | None = None


@router.get("/rules")
def rules() -> dict:
    return {"catalog": service.catalog(), "default": service.default()}


@router.get("/shippers")
def shippers() -> list[dict]:
    return service.list_shippers()


@router.post("/shippers")
def create(body: NewShipper) -> dict:
    return service.create_shipper(body.customs_code, body.alias)


@router.post("/shippers/check")
def check(body: NewShipper) -> dict:
    return service.check_new_shipper(body.customs_code, body.alias)


@router.get("/shippers/{shipper_id}")
def get(shipper_id: str) -> dict:
    return service.get_shipper(shipper_id)


@router.put("/shippers/{shipper_id}")
def save(shipper_id: str, body: SaveIn, request: Request) -> dict:
    since = (overrides.entry(shipper_id) or {}).get("rules_since")
    # 마지막 날은 필수(HS 결정 12/04): 화면이 오늘을 기본으로 채워 보낸다. 비어 오면 오늘 날짜로 둔다.
    body.valid_to = body.valid_to or date.today().isoformat()
    bad = versions.check_valid_to(body.valid_to, since)
    if bad:  # 날짜만 틀리면 설정도 저장하지 않고 고치게 한다(기록 뒤에는 못 고침)
        raise AppError("invalid_valid_to", bad, 422)
    saved = service.save_shipper_tracked(shipper_id, body.settings)
    out = saved.out
    # 규칙 버전 기록(AGENTS 5-6): 지금 결과물(=끝난 기간의 마지막 결과물)로. 실패해도 설정 저장은 그대로 — 결과는 rule_version으로 안내
    token = _token(request)
    out["rule_version"] = versions.record_change(
        shipper_id, saved.before, saved.after, saved.previous_rules_since, token, body.valid_to
    )
    # 규칙 버전 기준 확정(12/03): 새 규칙은 이 저장이 성공한 시각부터 새로 만드는 행에만 적용한다.
    # 저장 전에 있던 행은 모두 이전 규칙 기간의 행이므로 값·판단·신고건을 그대로 둔다(재계산하지 않음, final_value 유지).
    # (예전에는 여기서 rows_service.rebuild_all로 전체 재계산했다.)
    out["applies_to"] = "new_rows"
    return out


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
    return versions.current_view(shipper_id, get_rules(shipper_id), since)


@router.get("/shippers/{shipper_id}/rule-versions/held/{key}")
def rule_versions_held(shipper_id: str, key: str) -> dict:
    service.get_shipper(shipper_id)
    return versions.held_view(shipper_id, key)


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


@router.post("/shippers/{shipper_id}/rule-versions/held/{key}/valid-to")
def rule_versions_fix_held_end(shipper_id: str, key: str, body: FixEndIn) -> dict:
    service.get_shipper(shipper_id)
    return versions.fix_held_end(shipper_id, key, body.valid_to)


@router.get("/shippers/{shipper_id}/rule-versions/{version_id}")
def rule_versions_one(shipper_id: str, version_id: int, request: Request) -> dict:
    service.get_shipper(shipper_id)
    return versions.version_view(shipper_id, version_id, _token(request))


@router.get("/shippers/{shipper_id}/drive-folder")
def drive_folder(shipper_id: str) -> dict:
    return drive_folders.auto_folder(shipper_id)


@router.post("/shippers/{shipper_id}/dry-run")
def run(shipper_id: str, body: DryRunIn) -> dict:
    return dry_run(shipper_id, body.settings, body.bl_no)


@router.delete("/shippers/{shipper_id}")
def delete(shipper_id: str) -> dict:
    return service.delete_shipper(shipper_id)
