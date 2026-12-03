"""기업 설정(화주 규칙) 버전 기록 → Supabase rule_versions. 담당: KHS [신규] (PM 결정 12/03, A안)

기업 설정을 저장할 때 '그 규칙 기간'의 규칙 + 그 시점 결과물(검역이력·품목사항)을 한 줄 추가한다.
- Supabase 쓰기의 유일한 예외다. 이 표에 '추가'만 한다(고치기·지우기 함수는 만들지 않는다. 정책도 없다).
  다른 표는 지금처럼 읽기만(public_db.py). 쓰기 secret 키는 쓰지 않는다 — 로그인 토큰(authenticated)으로 넣는다.
- 결과물만: 선적서류 원본·추출 글자는 받지 않는다. 화주는 가명(A사·B사)만.
  보내기 전에 화주명·연락처를 한 번 더 가린다(masking.mask_screen) — 묶음(LSY snapshot)이 이미 가명이어도.
- 추가한 기록은 로컬 audit_log에 남긴다.
- 실패해도 예외를 던지지 않고 {"ok": False, "reason": …}를 돌려준다 — 기업 설정 저장 자체는 막지 않는다.

부르는 쪽(JUJ 설정 저장):
    from app.core.storage import rule_versions
    res = rule_versions.save_version(
        "A", name=..., valid_from="2026-11-25", valid_to="2026-12-03",
        changed=[...], rules={...}, snapshot=snapshot("A"), user_token=request.state.session["remote_token"],
    )
버전 이름 규칙·적용 시작일 자동 채우기·마지막 날 입력은 기업 설정(JUJ)이 정한다. 아래 helper는 기본값일 뿐이다.
재판단 규칙(PM 결정 12/03): 이전 규칙 기간의 행은 새 규칙으로 다시 판단하지 않는다. final_value는 그대로.
"""

import json
import re
from datetime import date
from typing import Any

import httpx
from pydantic import BaseModel, Field, ValidationError, field_validator

from app.core.config import get_settings
from app.core.storage import local_db

TABLE = "rule_versions"
LIST_FIELDS = "id,shipper,version_no,name,valid_from,valid_to,changed,created_at"
MAX_BYTES = 5_000_000  # 한 버전 묶음 상한(Supabase 요청 크기·비용 보호). 넘으면 저장하지 않고 이유를 돌려준다.
_SHIPPER_ID = re.compile(r"^[A-Z]$")


class RuleVersionIn(BaseModel):
    shipper: str = Field(pattern=r"^[A-Z]사$")
    version_no: int = Field(gt=0)
    name: str = Field(min_length=1, max_length=200)
    valid_from: date
    valid_to: date | None = None
    changed: list[dict[str, Any]] = []
    rules: dict[str, Any]
    snapshot: dict[str, Any]

    @field_validator("valid_to")
    @classmethod
    def _order(cls, v: date | None, info: Any) -> date | None:
        start = info.data.get("valid_from")
        if v is not None and start is not None and v < start:
            raise ValueError("적용 마지막 날이 시작일보다 앞입니다.")
        return v


def pseudonym(shipper_id: str) -> str:
    """'A' → 'A사'. 가명 id(A~Z 한 글자)가 아니면 ValueError."""
    if not _SHIPPER_ID.match(shipper_id):
        raise ValueError(f"화주 id는 A~Z 한 글자여야 합니다: {shipper_id!r}")
    return f"{shipper_id}사"


def default_name(shipper_id: str, valid_from: str, valid_to: str | None) -> str:
    """기본 버전 이름: 'A사 규칙 2026-11-25 ~ 2026-12-03'(마지막 날이 없으면 '~'). JUJ가 바꿔 써도 된다."""
    return f"{pseudonym(shipper_id)} 규칙 {valid_from} ~ {valid_to or ''}".rstrip()


def _ready(user_token: str | None) -> str:
    s = get_settings()
    if not s.supabase_url or not s.supabase_anon_key:
        return ".env에 SUPABASE_URL·SUPABASE_ANON_KEY가 없어 버전 기록을 남기지 못했습니다."
    if not user_token:
        return "Supabase 로그인 정보가 없어 버전 기록을 남기지 못했습니다. 다시 로그인해 주세요."
    return ""


def _headers(user_token: str) -> dict[str, str]:
    return {"apikey": get_settings().supabase_anon_key, "Authorization": f"Bearer {user_token}"}


def _url() -> str:
    return f"{get_settings().supabase_url}/rest/v1/{TABLE}"


def list_versions(shipper_id: str, user_token: str | None, limit: int = 100) -> list[dict]:
    """화주의 버전 목록(최신 먼저, 묶음·규칙 본문 없이). 못 읽으면 빈 목록."""
    if _ready(user_token):
        return []
    try:
        r = httpx.get(
            _url(),
            params={
                "shipper": f"eq.{pseudonym(shipper_id)}",
                "select": LIST_FIELDS,
                "order": "version_no.desc",
                "limit": str(limit),
            },
            headers=_headers(user_token or ""),
            timeout=30,
        )
    except httpx.HTTPError:
        return []
    return r.json() if r.status_code < 300 else []


def get_version(version_id: int, user_token: str | None) -> dict | None:
    """버전 하나(규칙·결과물 포함). 없거나 못 읽으면 None."""
    if _ready(user_token):
        return None
    try:
        r = httpx.get(
            _url(),
            params={"id": f"eq.{int(version_id)}", "select": "*"},
            headers=_headers(user_token or ""),
            timeout=30,
        )
    except httpx.HTTPError:
        return None
    rows = r.json() if r.status_code < 300 else []
    return rows[0] if rows else None


def next_valid_from(shipper_id: str, user_token: str | None, fallback: str) -> str:
    """새 버전의 적용 시작일 기본값 = 바로 전 버전을 저장한 날(YYYY-MM-DD). 첫 버전이면 fallback."""
    rows = list_versions(shipper_id, user_token, limit=1)
    if rows and rows[0].get("created_at"):
        return str(rows[0]["created_at"])[:10]
    return fallback


def save_version(
    shipper_id: str,
    *,
    name: str,
    valid_from: str,
    valid_to: str | None,
    changed: list[dict[str, Any]],
    rules: dict[str, Any],
    snapshot: dict[str, Any],
    user_token: str | None,
) -> dict:
    """버전 한 줄 추가. 성공 {"ok": True, "id", "version_no"} / 실패 {"ok": False, "reason"}."""
    from app.core.masking import mask_screen  # 늦게 불러 순환 import를 피한다

    reason = _ready(user_token)
    if reason:
        return {"ok": False, "reason": reason}
    try:
        shipper = pseudonym(shipper_id)
    except ValueError as e:
        return {"ok": False, "reason": str(e)}

    # 번호 = 지금 마지막 번호 + 1. 같은 순간 두 번 저장해 겹치면(unique 위반 409) 한 번만 다시 센다.
    for _ in range(2):
        last = list_versions(shipper_id, user_token, limit=1)
        version_no = int(last[0]["version_no"]) + 1 if last else 1
        try:
            body = RuleVersionIn(
                shipper=shipper,
                version_no=version_no,
                name=name,
                valid_from=valid_from,  # type: ignore[arg-type]
                valid_to=valid_to,  # type: ignore[arg-type]
                changed=changed,
                rules=rules,
                snapshot=snapshot,
            ).model_dump(mode="json")
        except ValidationError as e:
            return {
                "ok": False,
                "reason": f"버전 기록 형식이 맞지 않습니다: {e.errors()[0]['msg']}",
            }
        body = mask_screen(body)  # 화주명·연락처가 섞여 있어도 가린다(가명 A사·B사는 그대로)
        if len(json.dumps(body, ensure_ascii=False).encode()) > MAX_BYTES:
            return {"ok": False, "reason": "결과물이 너무 커서 버전 기록을 남기지 못했습니다."}
        try:
            r = httpx.post(
                _url(),
                json=body,
                headers={**_headers(user_token or ""), "Prefer": "return=representation"},
                timeout=60,
            )
        except httpx.HTTPError:
            return {
                "ok": False,
                "reason": "Supabase에 연결하지 못해 버전 기록을 남기지 못했습니다.",
            }
        if r.status_code == 409:
            continue
        if r.status_code in (401, 403):
            return {
                "ok": False,
                "reason": "Supabase 로그인이 만료됐거나 권한이 없습니다. 다시 로그인해 주세요.",
            }
        if r.status_code >= 300:
            return {"ok": False, "reason": f"버전 기록 저장 실패({r.status_code})"}
        row = (r.json() or [{}])[0]
        local_db.audit("rule_version_saved", f"{shipper}#{version_no}", name)
        return {"ok": True, "id": row.get("id"), "version_no": version_no}
    return {
        "ok": False,
        "reason": "다른 저장과 겹쳐 버전 번호를 정하지 못했습니다. 다시 저장해 주세요.",
    }
