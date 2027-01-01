"""Supabase 읽기 전용 접근. 표에 직접 쓰는 함수는 만들지 않는다(쓰기는 PM 스크립트, RULES 7-2). 담당: KHS

- 공개 표(material_codes, material_aliases, law_documents, fx_rates): publishable 키로 읽음
- 고객사 자료(samc_*): 로그인 토큰(user_token)이 있어야 읽힘. 없으면 RLS 때문에 0건
- 화주 공유 표(shippers, shipper_settings, HS 결정 12/10): 로그인 토큰으로 읽기. 쓰기는 표가 아니라
  Supabase 함수 2개(create_shipper, save_shipper_settings, security definer)만 부른다.
  마이그레이션 supabase/migrations/20261210000000_shared_shippers.sql (PM이 적용 전이면 404 → shared_not_ready)
"""

import hashlib
import hmac
from typing import Any

import httpx

from app.core.config import get_settings
from app.core.errors import AppError

PUBLIC_TABLES = {"material_codes", "material_aliases", "law_documents", "fx_rates"}
PRIVATE_TABLES = {
    "samc_files",
    "samc_texts",
    "samc_json",
    "samc_sheet_rows",
    "shippers",
    "shipper_settings",
}


def _headers(user_token: str | None) -> dict[str, str]:
    key = get_settings().supabase_anon_key
    return {"apikey": key, "Authorization": f"Bearer {user_token or key}"}


def select(
    table: str,
    params: dict[str, str] | None = None,
    user_token: str | None = None,
    limit: int = 1000,
) -> list[dict[str, Any]]:
    """PostgREST 조회. params 예: {"shipper": "eq.A기업", "select": "path,doc_kind"}"""
    s = get_settings()
    if table not in PUBLIC_TABLES | PRIVATE_TABLES:
        raise AppError("unknown_table", f"모르는 표: {table}", 400)
    if not s.supabase_url or not s.supabase_anon_key:
        raise AppError("supabase_not_set", ".env에 SUPABASE_URL·SUPABASE_ANON_KEY가 없습니다.", 503)
    q = {"limit": str(limit), **(params or {})}
    r = httpx.get(
        f"{s.supabase_url}/rest/v1/{table}", params=q, headers=_headers(user_token), timeout=30
    )
    if r.status_code >= 300:
        raise AppError("supabase_error", f"Supabase 조회 실패({r.status_code})", 502)
    return r.json()


SEED_PATTERNS = {
    "material_codes": (
        r"insert into public\.material_codes\(name, code, source, as_of\) values "
        r"\('((?:[^']|'')*)', '((?:[^']|'')*)'",
        ("name", "code"),
    ),
    "material_aliases": (
        r"insert into public\.material_aliases\(alias, name, source, as_of\) values "
        r"\('((?:[^']|'')*)', '((?:[^']|'')*)'",
        ("alias", "name"),
    ),
}


def _seed_rows(table: str) -> list[dict[str, Any]]:
    """PM PC의 data/public_seed.sql(build_public_seed.py 결과)에서 공개 표 읽기. 없으면 빈 목록.
    공전 원문(공개 고시)은 길어서 data/public_law.json에 따로 둔다(이관용 exe가 넣어 준다)."""
    import json
    import re

    if table == "law_documents":
        law = get_settings().data_path / "public_law.json"
        try:
            return json.loads(law.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return []
    pat = SEED_PATTERNS.get(table)
    path = get_settings().data_path / "public_seed.sql"
    if not pat or not path.exists():
        return []
    text = path.read_text(encoding="utf-8")
    keys = pat[1]
    return [
        {k: v.replace("''", "'") for k, v in zip(keys, m, strict=True)}
        for m in re.findall(pat[0], text)
    ]


def select_public(
    table: str, params: dict[str, str] | None = None, limit: int = 5000
) -> list[dict]:
    """공개 표 읽기: Supabase → (비었거나 못 읽으면) 로컬 public_seed.sql. 2026-11-25 Supabase 공개 표가
    비어 있는 것을 확인 → PM이 push_supabase.py를 돌리기 전까지 로컬 seed로 동작한다."""
    try:
        rows = select(table, params, limit=limit)
    except (AppError, httpx.HTTPError):
        rows = []
    return rows or _seed_rows(table)


def download_original(storage_path: str, user_token: str) -> bytes:
    """비공개 Storage(samc-originals)에서 원본 파일 받기. 로그인 토큰 필요."""
    s = get_settings()
    r = httpx.get(
        f"{s.supabase_url}/storage/v1/object/authenticated/samc-originals/{storage_path}",
        headers=_headers(user_token),
        timeout=60,
    )
    if r.status_code >= 300:
        raise AppError("supabase_error", f"원본 받기 실패({r.status_code})", 502)
    return r.content


# ── 화주 공유 표 (HS 결정 12/10) ─────────────────────────────────────────
# 화면 표시용 화주명은 넣고(로그인 계정만 읽기), 통관고유부호는 HMAC 값만 보낸다. 원문은 PC의 shipper_registry.json에만.


class SharedConflict(AppError):
    """다른 사람이 먼저 화주 설정을 바꿈 → 다시 불러온 뒤 저장."""

    def __init__(self, revision: int) -> None:
        super().__init__(
            "shipper_settings_conflict",
            "다른 사람이 먼저 이 화주 설정을 바꿨습니다. 다시 불러온 뒤 저장해 주세요.",
            409,
        )
        self.revision = revision


def _need_login(user_token: str | None) -> str:
    s = get_settings()
    if not s.supabase_url or not s.supabase_anon_key:
        raise AppError("supabase_not_set", ".env에 SUPABASE_URL·SUPABASE_ANON_KEY가 없습니다.", 503)
    if not user_token:
        raise AppError(
            "supabase_login", "Supabase 로그인 정보가 없습니다. 다시 로그인해 주세요.", 401
        )
    return user_token


def code_hmac(customs_code: str) -> str:
    """통관고유부호 → HMAC-SHA256(hex). 키는 .env SHIPPER_CODE_PEPPER(팀원 모두 같은 값). 원문은 보내지 않는다."""
    pepper = get_settings().shipper_code_pepper
    if not pepper:
        raise AppError(
            "pepper_not_set",
            ".env에 SHIPPER_CODE_PEPPER가 없어 화주를 공유 표에 올리지 못합니다.",
            503,
        )
    norm = "".join(customs_code.split()).upper()
    if not norm:
        raise AppError("code_empty", "통관고유부호가 비어 있습니다.", 400)
    return hmac.new(pepper.encode(), norm.encode(), hashlib.sha256).hexdigest()


def _rpc(name: str, body: dict[str, Any], user_token: str) -> list[dict[str, Any]]:
    s = get_settings()
    try:
        r = httpx.post(
            f"{s.supabase_url}/rest/v1/rpc/{name}",
            json=body,
            headers=_headers(user_token),
            timeout=30,
        )
    except httpx.HTTPError as e:
        raise AppError("supabase_offline", "Supabase에 연결하지 못했습니다.", 503) from e
    if r.status_code == 404:
        raise AppError(
            "shared_not_ready",
            "Supabase에 화주 공유 표가 아직 없습니다(마이그레이션 적용 전).",
            503,
        )
    if r.status_code in (401, 403):
        raise AppError(
            "supabase_login",
            "Supabase 로그인이 만료됐거나 권한이 없습니다. 다시 로그인해 주세요.",
            401,
        )
    if r.status_code >= 300:
        msg = r.text
        if "not_found" in msg:
            raise AppError("shipper_not_found", "공유 표에 없는 화주입니다.", 404)
        if "alias_exhausted" in msg:
            raise AppError(
                "alias_exhausted",
                "쓸 수 있는 가명(A~Z)이 모두 쓰였습니다. PM에게 알려 주세요.",
                409,
            )
        raise AppError("supabase_error", f"Supabase 함수 실패({r.status_code})", 502)
    out = r.json()
    return out if isinstance(out, list) else [out]


def list_shared_shippers(
    user_token: str | None, include_deleted: bool = False
) -> list[dict[str, Any]]:
    """화주 목록 + 각 화주 설정(revision·values·unset·exceptions). code_hmac은 돌려주지 않는다."""
    token = _need_login(user_token)
    params = {
        "select": "shipper_id,alias,shipper_name,status,created_by,created_at,"
        "shipper_settings(revision,values,unset,exceptions,updated_by,updated_at)",
        "order": "shipper_id.asc",
    }
    if not include_deleted:
        params["status"] = "eq.active"
    try:
        rows = select("shippers", params, user_token=token)
    except AppError as e:
        if e.code == "supabase_error" and "404" in str(e.message):
            raise AppError(
                "shared_not_ready",
                "Supabase에 화주 공유 표가 아직 없습니다(마이그레이션 적용 전).",
                503,
            ) from e
        raise
    for row in rows:
        st = row.pop("shipper_settings", None)
        if isinstance(st, list):
            st = st[0] if st else None
        row["settings"] = st or {"revision": 0, "values": {}, "unset": [], "exceptions": []}
    return rows


def create_shipper(
    customs_code: str,
    shipper_name: str,
    user_token: str | None,
    created_by: str = "",
    unset: list[str] | None = None,
) -> dict[str, Any]:
    """화주 추가 → {shipper_id, alias, existing}. 같은 통관고유부호가 이미 있으면 그 화주를 돌려준다(existing=True)."""
    token = _need_login(user_token)
    name = shipper_name.strip()
    if not name:
        raise AppError("name_empty", "화주명이 비어 있습니다.", 400)
    rows = _rpc(
        "create_shipper",
        {
            "p_code_hmac": code_hmac(customs_code),
            "p_shipper_name": name,
            "p_created_by": created_by,
            "p_unset": unset or [],
        },
        token,
    )
    if not rows:
        raise AppError("supabase_error", "Supabase 함수가 결과를 돌려주지 않았습니다.", 502)
    return {
        "shipper_id": rows[0]["shipper_id"],
        "alias": rows[0]["alias"],
        "existing": bool(rows[0]["existing"]),
    }


def save_shipper_settings(
    shipper_id: str,
    expected_revision: int,
    values: dict[str, Any],
    unset: list[str],
    exceptions: list[Any],
    user_token: str | None,
    updated_by: str = "",
) -> int:
    """화주 설정 저장 → 새 revision. 불러온 뒤 다른 사람이 먼저 바꿨으면 SharedConflict(409, 지금 revision 포함)."""
    token = _need_login(user_token)
    rows = _rpc(
        "save_shipper_settings",
        {
            "p_shipper_id": shipper_id,
            "p_expected_revision": expected_revision,
            "p_values": values,
            "p_unset": unset,
            "p_exceptions": exceptions,
            "p_updated_by": updated_by,
        },
        token,
    )
    if not rows:
        raise AppError("supabase_error", "Supabase 함수가 결과를 돌려주지 않았습니다.", 502)
    if rows[0]["conflict"]:
        raise SharedConflict(int(rows[0]["revision"]))
    return int(rows[0]["revision"])


def delete_shared_shipper(shipper_id: str, user_token: str | None, deleted_by: str = "") -> None:
    """공유 표에서 화주를 삭제 표시(status=deleted, 행은 남김). 다른 PC는 다음 받기 때 숨긴다.
    함수 delete_shipper는 supabase/migrations/20261211000000_delete_shipper.sql (PM 요청 12/11, PM 적용 전이면 shared_not_ready)."""
    token = _need_login(user_token)
    _rpc("delete_shipper", {"p_shipper_id": shipper_id, "p_deleted_by": deleted_by}, token)
