"""기업 설정(화주 규칙) 버전 기록 → Supabase rule_versions. 담당: KHS [신규] (PM 결정 12/03, A안)

기업 설정을 저장할 때 '그 규칙 기간'의 규칙 + 그 시점 결과물(검역이력·품목사항)을 한 줄 추가한다.
- Supabase 쓰기의 유일한 예외다. 이 표에 '추가'만 한다(고치기·지우기 함수는 만들지 않는다. 정책도 없다).
  다른 표는 지금처럼 읽기만(public_db.py). 쓰기 secret 키는 쓰지 않는다 — 로그인 토큰(authenticated)으로 넣는다.
- 결과물만: 선적서류 원본·추출 글자는 받지 않는다. 화주는 가명(A사·B사)만.
  보내기 전에 화주명·연락처를 한 번 더 가린다(masking.mask_screen) — 묶음(LSY snapshot)이 이미 가명이어도.
- 추가한 기록은 로컬 audit_log에 남긴다.
- 올리기 전에 민감한 값을 뺀다(strip_sensitive): 키 이름이 폴더·시트 ID·메일·토큰·비밀번호류인 항목은 통째로,
  값이 드라이브·시트 주소이거나 ID처럼 보이는 긴 글자면 그 값을 '[제외]'로. 메일 주소·전화는 mask_screen이 가린다.
- 실패해도 예외를 던지지 않고 {"ok": False, "reason": …}를 돌려준다 — 기업 설정 저장 자체는 막지 않는다.
  연결 문제(오프라인·로그인 만료·Supabase 오류)면 PC의 DATA_DIR/rule_versions_pending.jsonl에 보관하고
  ("queued": True), 다음 저장 때나 flush_pending()을 부를 때 먼저 올린다(보관 순서대로).

부르는 쪽(JUJ 설정 저장):
    from app.core.storage import rule_versions
    res = rule_versions.save_version(
        "A", name=..., valid_from="2026-11-25", valid_to="2026-12-03",
        changed=[...], rules={...}, snapshot=snapshot("A"), user_token=request.state.session["remote_token"],
    )
버전 이름 규칙·적용 시작일 자동 채우기·마지막 날 입력은 기업 설정(JUJ)이 정한다. 아래 helper는 기본값일 뿐이다.
재판단 규칙(PM 결정 12/03): 이전 규칙 기간의 행은 새 규칙으로 다시 판단하지 않는다. final_value는 그대로.

보강(JUJ 요청 ④ 12/04, supabase/migrations/20261204000000_rule_versions_v2.sql):
- A. 시작 시각: started_at(ISO, 시간대 포함)을 그대로 올린다. valid_from(날짜)은 started_at의 날짜로 채운다.
- B. 시작일 미상: valid_from·started_at을 둘 다 비우면 start_unknown=True로 올린다(임의 날짜 금지).
- C. 새 화주: 화주 id가 한 글자가 아니면(S0003 등) alias에 표시 가명(C사 등, 약칭 1~3자 + 사)을 준다.
  내부 id·실명은 올리지 않는다.
- 목록 조회는 list_versions_checked로 '기록 0건'과 '조회 실패'를 나눠 받을 수 있다.

마지막 날 수정(HS 결정 12/04, supabase/migrations/20261204010000_rule_versions_end_fix.sql):
- 마지막 날(valid_to)은 저장 때 담당자가 반드시 적는다. 고치고 싶으면 기존 줄을 고치거나 지우지 않고
  kind='end_fix', corrects=<고칠 버전 id>, valid_to=<새 날짜> 한 줄을 추가한다(fix_valid_to).
- 읽을 때(list_versions_checked·get_version) 버전마다 가장 최근 수정 값을 valid_to로 보여 주고,
  처음 값은 valid_to_original, 수정 이력은 valid_to_fixes[{valid_to, created_at}]로 붙인다.
"""

import json
import re
from datetime import date, datetime
from pathlib import Path
from typing import Any

import httpx
from pydantic import BaseModel, Field, ValidationError, field_validator

from app.core.config import get_settings
from app.core.storage import local_db

TABLE = "rule_versions"
LIST_FIELDS = "id,shipper,version_no,name,valid_from,started_at,start_unknown,valid_to,changed,created_at,kind"
FIX_FIELDS = "id,corrects,valid_to,name,created_at"
KIND_VERSION = "version"  # 규칙 기간 한 줄
KIND_END_FIX = "end_fix"  # 마지막 날 수정 한 줄(HS 결정 12/04): 원래 줄을 고치지 않고 아래에 추가
MAX_BYTES = 5_000_000  # 한 버전 묶음 상한(Supabase 요청 크기·비용 보호). 넘으면 저장하지 않고 이유를 돌려준다.
_SHIPPER_ID = re.compile(r"^[A-Z]$")
_ALIAS = re.compile(r"^[A-Z]{1,3}사$")  # 표시 가명: 화주 등록 약칭(^[A-Z]{1,3}$) + 사
PENDING_FILE = "rule_versions_pending.jsonl"
DROPPED = "[제외]"
# 키 이름에 이 글자가 들어가면 값을 통째로 뺀다(대소문자 무시).
_SENSITIVE_KEY = re.compile(
    r"(folder|sheet|spreadsheet|drive|file)_?id|e?-?mail|token|secret|password|passwd|api_?key|credential"
    r"|webhook|ip_?addr",
    re.IGNORECASE,
)
_GOOGLE_URL = re.compile(r"https?://(?:drive|docs|sheets)\.google\.com/\S*", re.IGNORECASE)
_ID_LIKE = re.compile(
    r"^[A-Za-z0-9_-]{28,}$"
)  # 드라이브·시트 ID 모양(28자 이상. 화물관리번호 19자 등은 남김, 글자+숫자 섞임)


class RuleVersionIn(BaseModel):
    shipper: str = Field(pattern=r"^[A-Z]{1,3}사$")
    version_no: int = Field(gt=0)
    name: str = Field(min_length=1, max_length=200)
    valid_from: date | None = None  # 시작일 미상이면 None
    started_at: datetime | None = None  # 시작 시각(시·분·초·시간대). 날짜만 알면 None
    start_unknown: bool = False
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

    @field_validator("started_at")
    @classmethod
    def _tz(cls, v: datetime | None) -> datetime | None:
        if v is not None and v.tzinfo is None:
            raise ValueError("시작 시각에 시간대가 없습니다(예: 2026-12-03T14:05:09+09:00).")
        return v


def strip_sensitive(value: Any) -> Any:
    """규칙·결과물에서 폴더·시트 ID, 메일, 토큰 같은 값을 뺀다(원본은 바꾸지 않고 새 값을 돌려준다)."""
    if isinstance(value, dict):
        return {
            k: (DROPPED if _SENSITIVE_KEY.search(str(k)) else strip_sensitive(v))
            for k, v in value.items()
        }
    if isinstance(value, list):
        return [strip_sensitive(v) for v in value]
    if isinstance(value, str):
        text = _GOOGLE_URL.sub(DROPPED, value)
        s = text.strip()
        if _ID_LIKE.match(s) and re.search(r"[A-Za-z]", s) and re.search(r"\d", s):
            return DROPPED
        return text
    return value


def pseudonym(shipper_id: str, alias: str | None = None) -> str:
    """표에 적을 화주 가명. 'A' → 'A사'. 새 화주(S0003 등)는 alias(C사 등, 약칭 1~3자 + 사)를 쓴다.
    alias를 주면 그 값을 쓴다(형식이 틀리면 ValueError). 둘 다 안 되면 ValueError."""
    if alias:
        if not _ALIAS.match(alias):
            raise ValueError(f"화주 가명은 영문 대문자 1~3자 + '사'여야 합니다: {alias!r}")
        return alias
    if not _SHIPPER_ID.match(shipper_id):
        raise ValueError(f"새 화주({shipper_id!r})는 표시 가명(alias, 예: C사)이 필요합니다.")
    return f"{shipper_id}사"


def default_name(
    shipper_id: str, valid_from: str | None, valid_to: str | None, alias: str | None = None
) -> str:
    """기본 버전 이름: 'A사 규칙 2026-11-25 ~ 2026-12-03'(마지막 날이 없으면 '~', 시작일 미상이면 '시작일 미상').
    JUJ가 바꿔 써도 된다."""
    start = valid_from or "시작일 미상"
    return f"{pseudonym(shipper_id, alias)} 규칙 {start} ~ {valid_to or ''}".rstrip()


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


def list_versions_checked(
    shipper_id: str, user_token: str | None, limit: int = 100, alias: str | None = None
) -> dict:
    """화주의 버전 목록(최신 먼저, 묶음·규칙 본문 없이)과 조회 성공 여부.
    {"ok": True, "rows": [...]} — rows가 비면 정말 기록 0건.
    {"ok": False, "rows": [], "reason": "..."} — 설정·로그인·연결·Supabase 문제로 못 읽음."""
    reason = _ready(user_token)
    if reason:
        return {"ok": False, "rows": [], "reason": reason}
    try:
        shipper = pseudonym(shipper_id, alias)
    except ValueError as e:
        return {"ok": False, "rows": [], "reason": str(e)}
    try:
        r = httpx.get(
            _url(),
            params={
                "shipper": f"eq.{shipper}",
                "kind": f"eq.{KIND_VERSION}",
                "select": LIST_FIELDS,
                "order": "version_no.desc",
                "limit": str(limit),
            },
            headers=_headers(user_token or ""),
            timeout=30,
        )
        fx = httpx.get(
            _url(),
            params={
                "shipper": f"eq.{shipper}",
                "kind": f"eq.{KIND_END_FIX}",
                "select": FIX_FIELDS,
                "order": "created_at.asc,id.asc",
            },
            headers=_headers(user_token or ""),
            timeout=30,
        )
    except httpx.HTTPError:
        return {"ok": False, "rows": [], "reason": "Supabase에 연결하지 못했습니다."}
    if r.status_code in (401, 403):
        return {
            "ok": False,
            "rows": [],
            "reason": "Supabase 로그인이 만료됐거나 권한이 없습니다. 다시 로그인해 주세요.",
        }
    if r.status_code >= 300:
        return {"ok": False, "rows": [], "reason": f"Supabase 조회 실패({r.status_code})"}
    fixes = fx.json() if fx.status_code < 300 else []
    return {"ok": True, "rows": [with_fixes(x, fixes) for x in r.json()]}


def with_fixes(row: dict, fixes: list[dict]) -> dict:
    """순수 함수: 버전 줄에 마지막 날 수정 줄을 붙인다. valid_to = 가장 최근 수정 값(없으면 처음 값)."""
    mine = [f for f in fixes if f.get("corrects") == row.get("id")]
    mine.sort(key=lambda f: (str(f.get("created_at") or ""), f.get("id") or 0))
    out = {
        **row,
        "valid_to_original": row.get("valid_to"),
        "valid_to_fixes": [
            {"valid_to": f.get("valid_to"), "created_at": f.get("created_at")} for f in mine
        ],
    }
    if mine:
        out["valid_to"] = mine[-1].get("valid_to")
    return out


def list_versions(
    shipper_id: str, user_token: str | None, limit: int = 100, alias: str | None = None
) -> list[dict]:
    """화주의 버전 목록(최신 먼저, 묶음·규칙 본문 없이). 못 읽으면 빈 목록(구분이 필요하면 list_versions_checked)."""
    return list_versions_checked(shipper_id, user_token, limit, alias)["rows"]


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
        rows = r.json() if r.status_code < 300 else []
        if not rows or rows[0].get("kind", KIND_VERSION) != KIND_VERSION:
            return None  # 수정 줄은 버전으로 보이지 않는다
        fx = httpx.get(
            _url(),
            params={
                "corrects": f"eq.{int(version_id)}",
                "kind": f"eq.{KIND_END_FIX}",
                "select": FIX_FIELDS,
            },
            headers=_headers(user_token or ""),
            timeout=30,
        )
    except httpx.HTTPError:
        return None
    return with_fixes(rows[0], fx.json() if fx.status_code < 300 else [])


def fix_valid_to(
    shipper_id: str,
    version_id: int,
    valid_to: str,
    user_token: str | None,
    alias: str | None = None,
) -> dict:
    """마지막 날 수정(HS 결정 12/04): 원래 줄은 그대로 두고 kind='end_fix' 한 줄을 추가한다.
    시작일·시작 시각은 고칠 버전에서 그대로 가져온다(표 check: 마지막 날 ≥ 시작일).
    {"ok": True, "valid_to"} / {"ok": False, "reason"} — 연결 문제여도 PC에 보관하지 않는다(다시 누르면 됨)."""
    from app.core.masking import mask_screen

    try:
        end = date.fromisoformat(valid_to)
    except (TypeError, ValueError):
        return {"ok": False, "reason": "마지막 날은 YYYY-MM-DD 형식이어야 합니다."}
    reason = _ready(user_token)
    if reason:
        return {"ok": False, "reason": reason}
    try:
        shipper = pseudonym(shipper_id, alias)
    except ValueError as e:
        return {"ok": False, "reason": str(e)}
    row = get_version(version_id, user_token)
    if not row or row.get("shipper") != shipper:
        return {
            "ok": False,
            "reason": "고칠 버전 기록을 찾지 못했습니다(다른 화주이거나 조회 실패).",
        }
    start = row.get("valid_from")
    if start and end < date.fromisoformat(str(start)[:10]):
        return {"ok": False, "reason": f"마지막 날이 이 규칙의 시작일({start})보다 앞입니다."}
    if str(row.get("valid_to") or "") == end.isoformat():
        return {"ok": True, "valid_to": end.isoformat(), "unchanged": True}
    item = mask_screen(
        {
            "shipper": shipper,
            "kind": KIND_END_FIX,
            "corrects": int(version_id),
            "version_no": None,
            "name": f"{row.get('name') or shipper} — 마지막 날 수정 {end.isoformat()}"[:200],
            "valid_from": row.get("valid_from"),
            "started_at": row.get("started_at"),
            "start_unknown": bool(row.get("start_unknown")),
            "valid_to": end.isoformat(),
            "changed": [
                {"key": "valid_to", "before": row.get("valid_to"), "after": end.isoformat()}
            ],
            "rules": {},
            "snapshot": {},
        }
    )
    try:
        r = httpx.post(
            _url(),
            json=item,
            headers={**_headers(user_token or ""), "Prefer": "return=minimal"},
            timeout=30,
        )
    except httpx.HTTPError:
        return {"ok": False, "reason": "Supabase에 연결하지 못했습니다. 잠시 뒤 다시 눌러 주세요."}
    if r.status_code in (401, 403):
        return {
            "ok": False,
            "reason": "Supabase 로그인이 만료됐거나 권한이 없습니다. 다시 로그인해 주세요.",
        }
    if r.status_code >= 300:
        return {"ok": False, "reason": f"마지막 날 수정 저장 실패({r.status_code})"}
    local_db.audit("rule_version_end_fixed", f"{shipper}#{row.get('version_no')}", end.isoformat())
    return {"ok": True, "valid_to": end.isoformat()}


def next_valid_from(
    shipper_id: str, user_token: str | None, fallback: str, alias: str | None = None
) -> str:
    """새 버전의 적용 시작일 기본값 = 바로 전 버전을 저장한 날(YYYY-MM-DD). 첫 버전이면 fallback."""
    rows = list_versions(shipper_id, user_token, limit=1, alias=alias)
    if rows and rows[0].get("created_at"):
        return str(rows[0]["created_at"])[:10]
    return fallback


def _pending_path() -> Path:
    return get_settings().data_path / PENDING_FILE


def _read_pending() -> list[dict]:
    path = _pending_path()
    if not path.exists():
        return []
    out = []
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            out.append(json.loads(line))
        except ValueError:
            continue
    return out


def _write_pending(items: list[dict]) -> None:
    path = _pending_path()
    if not items:
        path.unlink(missing_ok=True)
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "".join(json.dumps(x, ensure_ascii=False) + "\n" for x in items), encoding="utf-8"
    )


def pending_count() -> int:
    """PC에 보관 중인(아직 못 올린) 버전 수. 화면 안내용."""
    return len(_read_pending())


class _Retry(Exception):
    """연결 문제: 보관했다가 나중에 다시 올린다."""


def _insert(item: dict, user_token: str) -> int:
    """item(번호 없는 본문) → 번호를 정해 한 줄 추가. 성공하면 번호. 연결 문제면 _Retry, 형식 문제면 ValueError."""
    for _ in range(2):  # 같은 순간 두 번 저장해 번호가 겹치면(409) 한 번만 다시 센다
        try:
            r = httpx.get(
                _url(),
                params={
                    "shipper": f"eq.{item['shipper']}",
                    "kind": f"eq.{KIND_VERSION}",  # 수정 줄(version_no 없음)은 번호 세기에서 뺀다
                    "select": "version_no",
                    "order": "version_no.desc",
                    "limit": "1",
                },
                headers=_headers(user_token),
                timeout=30,
            )
        except httpx.HTTPError as e:
            raise _Retry("Supabase에 연결하지 못했습니다.") from e
        if r.status_code in (401, 403):
            raise _Retry("Supabase 로그인이 만료됐거나 권한이 없습니다. 다시 로그인해 주세요.")
        if r.status_code >= 300:
            raise _Retry(f"Supabase 조회 실패({r.status_code})")
        last = r.json()
        version_no = int(last[0]["version_no"]) + 1 if last else 1
        try:
            r = httpx.post(
                _url(),
                json={**item, "version_no": version_no},
                headers={**_headers(user_token), "Prefer": "return=minimal"},
                timeout=60,
            )
        except httpx.HTTPError as e:
            raise _Retry("Supabase에 연결하지 못했습니다.") from e
        if r.status_code == 409:
            continue
        if r.status_code in (401, 403):
            raise _Retry("Supabase 로그인이 만료됐거나 권한이 없습니다. 다시 로그인해 주세요.")
        if r.status_code >= 500:
            raise _Retry(f"Supabase 오류({r.status_code})")
        if r.status_code >= 300:
            raise ValueError(f"버전 기록 저장 실패({r.status_code})")
        local_db.audit("rule_version_saved", f"{item['shipper']}#{version_no}", item["name"])
        return version_no
    raise _Retry("다른 저장과 겹쳐 버전 번호를 정하지 못했습니다.")


def flush_pending(user_token: str | None) -> dict:
    """PC에 보관한 버전을 순서대로 올린다. 연결이 다시 끊기면 남은 것은 그대로 둔다.
    형식이 틀려 Supabase가 거절한 것은 영영 못 올라가므로 빼고 audit_log에 남긴다."""
    items = _read_pending()
    if not items:
        return {"sent": 0, "left": 0}
    if _ready(user_token):
        return {"sent": 0, "left": len(items)}
    sent = 0
    while items:
        try:
            _insert(items[0], user_token or "")
        except _Retry:
            break
        except ValueError as e:
            local_db.audit("rule_version_dropped", items[0].get("shipper", ""), str(e))
        else:
            sent += 1
        items.pop(0)
        _write_pending(items)
    return {"sent": sent, "left": len(items)}


def save_version(
    shipper_id: str,
    *,
    name: str,
    valid_from: str | None,
    valid_to: str | None,
    changed: list[dict[str, Any]],
    rules: dict[str, Any],
    snapshot: dict[str, Any],
    user_token: str | None,
    started_at: str | None = None,
    alias: str | None = None,
) -> dict:
    """버전 한 줄 추가.
    started_at: 시작 시각(ISO, 시간대 포함). 주면 valid_from을 비워도 그 날짜로 채운다.
    valid_from·started_at이 둘 다 없으면 '시작일 미상'(start_unknown)으로 올린다 — 임의 날짜를 넣지 않는다.
    alias: 새 화주(S0003 등)의 표시 가명(C사 등). 한 글자 화주 id(A·B)는 비워도 된다.
    성공 {"ok": True, "version_no"} / 보관 {"ok": False, "queued": True, "reason"} / 실패 {"ok": False, "reason"}."""
    from app.core.masking import mask_screen  # 늦게 불러 순환 import를 피한다

    if started_at and not valid_from:
        valid_from = started_at[:10]  # 시작 시각의 (그 시간대) 날짜
    try:
        shipper = pseudonym(shipper_id, alias)
        item = RuleVersionIn(
            shipper=shipper,
            version_no=1,  # 자리표시: 실제 번호는 올릴 때 정한다
            name=name,
            valid_from=valid_from,  # type: ignore[arg-type]
            started_at=started_at,  # type: ignore[arg-type]
            start_unknown=not valid_from,
            valid_to=valid_to,  # type: ignore[arg-type]
            changed=changed,
            rules=rules,
            snapshot=snapshot,
        ).model_dump(mode="json")
    except ValueError as e:  # ValidationError 포함
        msg = e.errors()[0]["msg"] if isinstance(e, ValidationError) else str(e)
        return {"ok": False, "reason": f"버전 기록 형식이 맞지 않습니다: {msg}"}
    item.pop("version_no")
    for k in ("changed", "rules", "snapshot"):
        item[k] = strip_sensitive(item[k])  # 폴더·시트 ID, 메일, 토큰 빼기
    item = mask_screen(item)  # 화주명·연락처 가리기(가명 A사·B사는 그대로)
    if len(json.dumps(item, ensure_ascii=False).encode()) > MAX_BYTES:
        return {"ok": False, "reason": "결과물이 너무 커서 버전 기록을 남기지 못했습니다."}

    def _queue(reason: str) -> dict:
        _write_pending([*_read_pending(), item])
        local_db.audit("rule_version_queued", shipper, item["name"])
        return {
            "ok": False,
            "queued": True,
            "reason": f"{reason} 이 PC에 보관했다가 다음 저장 때 올립니다.",
        }

    reason = _ready(user_token)
    if reason:
        return _queue(reason)
    if flush_pending(user_token)["left"]:  # 앞서 못 올린 것이 먼저(순서 유지)
        return _queue("앞서 보관한 버전을 아직 올리지 못했습니다.")
    try:
        version_no = _insert(item, user_token or "")
    except _Retry as e:
        return _queue(str(e))
    except ValueError as e:
        return {"ok": False, "reason": str(e)}
    return {"ok": True, "version_no": version_no}
