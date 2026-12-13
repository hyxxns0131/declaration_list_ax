"""로그인: 프로그램 계정 1개(.env ADMIN_USERNAME), Supabase 로그인 계정과 같음 (RULES 7-4). 담당: KHS

확인 순서
1. SUPABASE_URL·키가 있으면 Supabase Auth(<username>@declaration.local)로 확인 → 그 토큰을 세션에 둔다
   (고객사 자료 samc_* 읽기에 씀).
2. Supabase를 못 쓰면(키 없음·오프라인) .env의 ADMIN_USERNAME·ADMIN_PASSWORD와 비교한다.
비밀번호·토큰 평문은 로그·audit_log에 남기지 않는다. 세션 토큰은 해시만 저장한다.
"""

import base64
import hashlib
import hmac
import json
import secrets
from datetime import UTC, datetime, timedelta

import httpx

from app.core import config
from app.core.config import get_settings
from app.core.errors import AppError
from app.core.storage import local_db

EMAIL_DOMAIN = "declaration.local"
BAD_LOGIN = "아이디 또는 비밀번호가 맞지 않습니다."


def _now() -> datetime:
    return datetime.now(UTC)


def _iso(dt: datetime) -> str:
    return dt.strftime("%Y-%m-%d %H:%M:%S")


def _hash(token: str) -> str:
    key = (get_settings().auth_secret_key or "dev-only").encode()
    return hmac.new(key, token.encode(), hashlib.sha256).hexdigest()


def _check_lock(username: str) -> None:
    with local_db.transaction() as conn:
        row = conn.execute(
            "select locked_until from login_failures where username=?", (username,)
        ).fetchone()
    if row and row["locked_until"] and row["locked_until"] > _iso(_now()):
        minutes = get_settings().auth_lock_minutes
        raise AppError("locked", f"{minutes}분 뒤 다시 시도하세요.", 429)


def _record_failure(username: str) -> None:
    s = get_settings()
    with local_db.transaction() as conn:
        conn.execute(
            "insert into login_failures(username, count) values (?, 1) "
            "on conflict(username) do update set count = count + 1",
            (username,),
        )
        count = conn.execute(
            "select count from login_failures where username=?", (username,)
        ).fetchone()["count"]
        if count >= s.auth_max_failures:
            until = _iso(_now() + timedelta(minutes=s.auth_lock_minutes))
            conn.execute(
                "update login_failures set count=0, locked_until=? where username=?",
                (until, username),
            )


def _supabase_login(username: str, password: str) -> str | None:
    """성공하면 access_token, 틀리면 None. Supabase를 못 쓰면 예외."""
    s = get_settings()
    r = httpx.post(
        f"{s.supabase_url}/auth/v1/token?grant_type=password",
        headers={"apikey": s.supabase_anon_key},
        json={"email": f"{username}@{EMAIL_DOMAIN}", "password": password},
        timeout=15,
    )
    if r.status_code == 200:
        return r.json()["access_token"]
    if r.status_code in (400, 401):
        return None
    raise httpx.HTTPError(f"supabase {r.status_code}")


def _local_login(username: str, password: str) -> bool:
    s = get_settings()
    if not s.admin_username or not s.admin_password:
        raise AppError("auth_not_set", ".env에 ADMIN_USERNAME·ADMIN_PASSWORD가 없습니다.", 503)
    return hmac.compare_digest(username, s.admin_username) and hmac.compare_digest(
        password, s.admin_password
    )


def login(username: str, password: str) -> tuple[str, str]:
    """(세션 토큰, 만료 시각)을 돌려준다."""
    s = get_settings()
    _check_lock(username)
    remote_token: str | None = None
    ok = False
    if s.supabase_url and s.supabase_anon_key:
        try:
            remote_token = _supabase_login(username, password)
            ok = remote_token is not None
        except httpx.HTTPError:
            ok = _local_login(username, password)  # 오프라인: .env로 확인
    else:
        ok = _local_login(username, password)
    if not ok:
        _record_failure(username)
        local_db.audit("login_failed", username)
        raise AppError("bad_login", BAD_LOGIN, 401)

    exp_dt = _now() + timedelta(hours=s.auth_session_hours)
    expires = _iso(exp_dt)
    # 배포(Vercel)는 요청마다 다른 서버·빈 /tmp일 수 있어 DB 세션을 못 찾는다 → 서명 토큰(DB 없이 확인, HS 12/13 "로그인이 안 돼")
    stateless = config.ON_VERCEL and bool(_sign_key())  # 비밀 키가 없으면 위조될 수 있어 쓰지 않음
    token = _signed(int(exp_dt.timestamp())) if stateless else secrets.token_urlsafe(32)
    if remote_token:
        _shared["remote"] = remote_token
    with local_db.transaction() as conn:
        conn.execute("delete from login_failures where username=?", (username,))
        conn.execute(
            "insert into sessions(token_hash, remote_token, expires_at) values (?, ?, ?)",
            (_hash(token), remote_token, expires),
        )
    local_db.audit("login", username)
    return token, expires


# Supabase 로그인 토큰은 1시간이면 만료되는데 프로그램 세션은 12시간이다(HS 12/09: '규칙 버전 기록을 읽지 못했습니다
# … 다시 로그인'). 만료 5분 전부터는 .env 프로그램 계정(계정은 1개, RULES 7-4)으로 Supabase에 다시 로그인해 바꿔 둔다.
REMOTE_RENEW_SEC = 300


def _token_exp(jwt: str | None) -> int | None:
    """JWT의 만료 시각(exp, 초). 서명은 확인하지 않는다(만료 시각만 본다). 모르면 None."""
    try:
        part = (jwt or "").split(".")[1]
        data = json.loads(base64.urlsafe_b64decode(part + "=" * (-len(part) % 4)))
        return int(data["exp"])
    except (IndexError, ValueError, KeyError, TypeError):
        return None


def _renew_remote(token_hash: str, remote_token: str | None) -> str | None:
    """만료가 가까우면 새 Supabase 토큰으로 바꿔 저장. 못 바꾸면 그대로(화면이 '다시 로그인'을 안내)."""
    exp = _token_exp(remote_token)
    if remote_token is None or exp is None or exp - _now().timestamp() > REMOTE_RENEW_SEC:
        return remote_token
    s = get_settings()
    if not (s.supabase_url and s.supabase_anon_key and s.admin_username and s.admin_password):
        return remote_token
    try:
        new = _supabase_login(s.admin_username, s.admin_password)
    except httpx.HTTPError:
        return remote_token
    if not new:
        return remote_token
    with local_db.transaction() as conn:
        conn.execute("update sessions set remote_token=? where token_hash=?", (new, token_hash))
    return new


SIGNED_PREFIX = "s1."
_shared: dict[str, str] = {}  # 서명 토큰용 Supabase 토큰(계정 1개라 서버 안에서 같이 씀, RULES 7-4)


def _sign_key() -> str:
    """서명 키: AUTH_SECRET_KEY, 없으면 프로그램 계정 비밀번호(둘 다 서버에만 있는 값). 둘 다 없으면 서명 세션을 쓰지 않는다
    (배포 환경 변수에 AUTH_SECRET_KEY를 빠뜨려도 로그인이 풀리지 않게, HS 12/13)."""
    s = get_settings()
    return s.auth_secret_key or s.admin_password


def _sig(body: str) -> str:
    key = _sign_key().encode()
    return hmac.new(key, ("signed:" + body).encode(), hashlib.sha256).hexdigest()[:43]


def _signed(exp: int) -> str:
    body = base64.urlsafe_b64encode(json.dumps({"exp": exp}).encode()).decode().rstrip("=")
    return f"{SIGNED_PREFIX}{body}.{_sig(body)}"


def _signed_ok(token: str) -> bool:
    if not _sign_key():
        return False
    try:
        body, sig = token[len(SIGNED_PREFIX) :].split(".", 1)
        if not hmac.compare_digest(sig, _sig(body)):
            return False
        data = json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)))
        return int(data["exp"]) > _now().timestamp()
    except (ValueError, KeyError, TypeError):
        return False


def _shared_remote() -> str | None:
    """서명 토큰 세션의 Supabase 토큰: 이 서버에 있으면 쓰고(만료 가까우면 갱신), 없으면 프로그램 계정으로 받아 둔다."""
    cur = _shared.get("remote")
    exp = _token_exp(cur)
    if cur and exp and exp - _now().timestamp() > REMOTE_RENEW_SEC:
        return cur
    s = get_settings()
    if not (s.supabase_url and s.supabase_anon_key and s.admin_username and s.admin_password):
        return cur
    try:
        new = _supabase_login(s.admin_username, s.admin_password)
    except httpx.HTTPError:
        return cur
    if new:
        _shared["remote"] = new
    return new or cur


def session(token: str) -> dict | None:
    """유효한 세션이면 {"remote_token": ...}, 아니면 None."""
    if token.startswith(SIGNED_PREFIX):
        return {"remote_token": _shared_remote()} if _signed_ok(token) else None
    with local_db.transaction() as conn:
        row = conn.execute(
            "select remote_token, expires_at from sessions where token_hash=?", (_hash(token),)
        ).fetchone()
    if not row or row["expires_at"] <= _iso(_now()):
        return None
    return {"remote_token": _renew_remote(_hash(token), row["remote_token"])}


def logout(token: str) -> None:
    with local_db.transaction() as conn:
        conn.execute("delete from sessions where token_hash=?", (_hash(token),))
    local_db.audit("logout")
