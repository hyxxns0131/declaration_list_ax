"""화주 목록·화주 설정을 Supabase 공유 표와 맞추기 (HS 결정 12/10). 담당: KHS

- Supabase(shippers, shipper_settings)가 팀 공통 원본이다. PC의 DATA_DIR 파일(shipper_settings.json,
  shipper_registry.json)은 사본으로 두고, 화면은 지금처럼 사본을 읽는다(오프라인에서도 동작).
- 받기(pull): 화주 목록·설정 화면을 열 때 공유 표를 읽어 사본을 고친다(PULL_EVERY_SEC마다 최대 1번).
  · 다른 PC가 추가한 화주 → 사본에 새 화주로 추가(화주명·가명·id 그대로, 통관고유부호 원문은 없음)
  · 공유 revision이 사본보다 새것 → 사본 설정을 공유 값으로 바꾼다
  · 공유 표에서 삭제된 화주 → 사본에도 삭제 표시
- 올리기(push): 화면 저장이 끝나면 공유 표 함수 save_shipper_settings를 부른다. 불러온 뒤 남이 먼저 바꿨으면
  저장 전에 409로 막는다(check_before_save). 연결이 안 되면 shared_pending으로 남겼다가 다음 받기 때 올린다.
- 화주 추가: 공유 표 함수 create_shipper가 id·가명을 정한 뒤 사본에 같은 id로 만든다.
- 공유 표가 아직 없거나(마이그레이션 적용 전) 로그인 토큰이 없으면 지금처럼 PC 사본만 쓴다.
- 통관고유부호는 HMAC만 보낸다(public_db.code_hmac). 실제 부호·드라이브 ID는 보내지 않는다.
"""

import logging
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Any

from app.a4_settings.engine.service import UNSET, blank_unset, never_unset_keys, preview_rules
from app.a4_settings.shippers import identity, overrides, registry
from app.a4_settings.versions import ledger
from app.core.errors import AppError
from app.core.storage import local_db, public_db

log = logging.getLogger(__name__)

PULL_EVERY_SEC = 15  # 화면을 열 때마다 받되, 이 간격 안에서는 다시 받지 않는다
FAIL_WAIT_SEC = 60  # 공유 표가 없거나 연결 실패면 이만큼 쉬었다 다시 시도
REV = "shared_revision"
PENDING = "shared_pending"
EXC = "exceptions"

_lock = threading.Lock()
_state: dict[str, Any] = {"last": 0.0, "wait_until": 0.0, "status": "never", "message": ""}


def status() -> dict:
    """연결 설정 화면용 상태(마지막 받기 결과). 값·이름은 넣지 않는다."""
    return {k: _state[k] for k in ("status", "message")} | {"last": _state["last"]}


def _offline_codes() -> set[str]:
    return {"shared_not_ready", "supabase_offline", "supabase_login", "supabase_not_set"}


def _split(values: dict) -> tuple[dict, list]:
    v = dict(values or {})
    exc = v.pop(EXC, None) or []
    return v, list(exc)


def _join(values: dict, exceptions: list) -> dict:
    v = dict(values or {})
    if exceptions:
        v[EXC] = list(exceptions)
    return v


def _push_one(sid: str, entry: dict, token: str) -> int:
    """사본 항목을 공유 표에 올린다 → 새 revision. 충돌이면 public_db.SharedConflict."""
    values, exc = _split(entry.get("values") or {})
    return public_db.save_shipper_settings(
        sid,
        int(entry.get(REV) or 1),
        values,
        sorted(entry.get(UNSET) or []),
        exc,
        token,
        updated_by="program",
    )


def pull(user_token: str | None, force: bool = False) -> dict:
    """공유 표 → PC 사본. 결과 {"status": ok|skipped|offline, "added": n, "updated": n, "pushed": n}."""
    now = time.time()
    if not user_token:
        return {"status": "skipped", "reason": "no_token"}
    if not force and (now - _state["last"] < PULL_EVERY_SEC or now < _state["wait_until"]):
        return {"status": "skipped", "reason": "recent"}
    if not _lock.acquire(blocking=False):
        return {"status": "skipped", "reason": "busy"}
    try:
        _state["last"] = now
        try:
            rows = public_db.list_shared_shippers(user_token, include_deleted=True)
        except AppError as e:
            if e.code in _offline_codes():
                _state.update(wait_until=now + FAIL_WAIT_SEC, status="offline", message=e.message)
                return {"status": "offline", "reason": e.code}
            raise
        out = _apply(rows, user_token)
        _state.update(status="ok", message="", wait_until=0.0)
        return {"status": "ok", **out}
    finally:
        _lock.release()


def _apply(rows: list[dict], token: str) -> dict:
    added = updated = pushed = 0
    unset_key = UNSET
    with registry.locked():
        store = overrides.load()
        reg = registry.load()
        changed_store = changed_reg = False
        for row in rows:
            sid = str(row["shipper_id"])
            st = row.get("settings") or {}
            remote_rev = int(st.get("revision") or 0)
            entry = dict(store["shippers"].get(sid) or {})
            deleted = row.get("status") == "deleted"

            # 화주 이름·가명(등록부). 부호 원문은 공유 표에 없으므로 이 PC에 있으면 그대로 둔다
            if sid not in ("A", "B"):
                r = dict(reg["shippers"].get(sid) or {})
                want = {
                    "alias": row.get("alias") or r.get("alias", ""),
                    "shipper_name": row.get("shipper_name") or r.get("shipper_name", ""),
                    "status": registry.DELETED if deleted else registry.ACTIVE,
                }
                if any(r.get(k) != v for k, v in want.items()):
                    r.update(want)
                    r.setdefault(
                        "customs_code", ""
                    )  # 다른 PC가 만든 화주: 원문 부호 없음(HMAC만 공유)
                    r.setdefault("created_at", str(row.get("created_at") or ""))
                    r["shared"] = True
                    reg["shippers"][sid] = r
                    changed_reg = True

            if deleted:
                if entry and not entry.get("deleted"):
                    entry["deleted"] = True
                    entry["deleted_at"] = datetime.now().isoformat(timespec="seconds")
                    store["shippers"][sid] = entry
                    changed_store = True
                continue

            if not entry and sid not in ("A", "B"):  # 다른 PC가 추가한 화주
                entry = {
                    "created": True,
                    "display_name": identity.display_name(str(row.get("alias") or "")),
                    "created_at": str(row.get("created_at") or ""),
                    "rules_since": str(st.get("updated_at") or row.get("created_at") or ""),
                }
                added += 1

            first_sync = REV not in entry
            local_values = entry.get("values") or {}
            if entry.get(PENDING) or (
                first_sync and local_values and remote_rev <= 1 and not st.get("values")
            ):
                # 이 PC에서 바꾼 뒤 못 올린 설정(또는 처음 맞출 때 공유 표가 비어 있음) → 먼저 올린다
                entry.setdefault(REV, max(remote_rev, 1))
                store["shippers"][sid] = entry
                changed_store = True
                try:
                    entry[REV] = _push_one(sid, entry, token)
                    entry.pop(PENDING, None)
                    pushed += 1
                    continue  # 이 PC 값이 최신
                except public_db.SharedConflict:
                    # 다른 사람이 먼저 저장 → 공유 값이 이긴다(아래에서 사본을 바꿈)
                    log.warning("shared settings conflict on pending push: %s", sid)
                    entry.pop(PENDING, None)
                    entry[REV] = 0
                except AppError as e:
                    if e.code not in _offline_codes():
                        raise
                    entry[PENDING] = True
                    continue  # 아직 못 올림: 사본 값을 지킨다

            if remote_rev and remote_rev != int(entry.get(REV) or 0):
                new_values = _join(st.get("values") or {}, st.get("exceptions") or [])
                new_unset = sorted(st.get("unset") or [])
                if new_values != local_values or new_unset != sorted(entry.get(unset_key) or []):
                    entry["values"] = new_values
                    if new_unset:
                        entry[unset_key] = new_unset
                    else:
                        entry.pop(unset_key, None)
                    # 다른 PC가 규칙을 바꿈 → 이 PC의 새 규칙 기간 시작 = 공유 표 저장 시각
                    if st.get("updated_at") and not first_sync:
                        _close_period(sid, entry, local_values, str(st["updated_at"]))
                        entry["rules_since"] = str(st["updated_at"])
                    updated += 1
                entry[REV] = remote_rev
                entry["saved_at"] = datetime.now().isoformat(timespec="seconds")
                store["shippers"][sid] = entry
                changed_store = True
            elif sid in store["shippers"] or entry:
                if entry != store["shippers"].get(sid):
                    store["shippers"][sid] = entry
                    changed_store = True
        if changed_reg:
            registry.save(reg)
        if changed_store:
            overrides.save(store)
    if added or updated or pushed:
        local_db.audit(
            "shipper_shared_pull", "", f"added={added},updated={updated},pushed={pushed}"
        )
    return {"added": added, "updated": updated, "pushed": pushed}


def _close_period(sid: str, entry: dict, old_values: dict, new_since: str) -> None:
    """끝나는 규칙 기간을 PC 장부(ledger)에 남긴다 — 이 PC에서 저장할 때(versions.record_change)와 같은 줄.
    없으면 그 기간 행의 품목사항이 '당시 규칙 확인 필요: 이 규칙 기간의 기록이 없습니다'로 막힌다(HS 12/10)."""
    from app.a4_settings.versions.service import rules_of

    try:
        old_unset = sorted(set(entry.get(UNSET) or []) - never_unset_keys())
        before = blank_unset(preview_rules(sid, old_values), old_unset)
        ledger.append(
            sid,
            started_at=entry.get("rules_since") or None,
            ended_at=new_since,
            rules=rules_of(before),
        )
    except Exception:
        log.warning("rule period ledger failed on shared pull: %s", sid)


def check_before_save(shipper_id: str, user_token: str | None) -> None:
    """저장 전에: 이 PC 사본을 불러온 뒤 다른 사람이 먼저 바꿨으면 받아 오고 409로 막는다."""
    if not user_token:
        return
    try:
        rows = public_db.list_shared_shippers(user_token)
    except AppError as e:
        if e.code in _offline_codes():
            return  # 공유 표를 못 읽으면 이 PC 사본으로 저장하고 나중에 올린다
        raise
    row = next((r for r in rows if r["shipper_id"] == shipper_id), None)
    entry = overrides.entry(shipper_id) or {}
    if row is None or REV not in entry:
        return
    remote_rev = int((row.get("settings") or {}).get("revision") or 0)
    if remote_rev > int(entry.get(REV) or 0):
        pull(user_token, force=True)
        raise public_db.SharedConflict(remote_rev)


def push_after_save(shipper_id: str, user_token: str | None) -> dict:
    """화면 저장이 끝난 뒤 공유 표에 올린다. 실패해도 저장은 그대로(다음 받기 때 다시 올림)."""
    with registry.locked():
        store = overrides.load()
        entry = dict(store["shippers"].get(shipper_id) or {})
        if not entry:
            return {"status": "skipped"}
        try:
            if not user_token:
                raise AppError("supabase_login", "로그인 정보 없음", 401)
            entry.setdefault(REV, 1)
            entry[REV] = _push_one(shipper_id, entry, user_token)
            entry.pop(PENDING, None)
            result = {"status": "ok", "revision": entry[REV]}
        except public_db.SharedConflict as e:
            entry[PENDING] = True
            store["shippers"][shipper_id] = entry
            overrides.save(store)
            raise AppError(e.code, e.message + " (이 PC에는 저장됨)", 409) from None
        except AppError as e:
            if e.code not in _offline_codes():
                raise
            entry[PENDING] = True
            result = {
                "status": "pending",
                "message": "공유 표에 아직 못 올렸습니다. 연결되면 자동으로 올립니다.",
            }
        store["shippers"][shipper_id] = entry
        overrides.save(store)
    return result


def push_delete(shipper_id: str, user_token: str | None) -> dict:
    """이 PC에서 화주를 지운 뒤 공유 표에도 삭제 표시를 올린다(PM 요청 12/11) → 다른 PC에서도 숨겨진다.
    연결이 안 되면 이 PC 삭제는 그대로 두고 pending을 돌려준다(화면은 안내만)."""
    try:
        public_db.delete_shared_shipper(shipper_id, user_token, deleted_by="program")
    except AppError as e:
        if e.code in _offline_codes():
            return {
                "status": "pending",
                "message": "공유 표에 아직 못 올려 다른 PC에는 남아 있습니다. 연결 뒤 다시 삭제해 주세요.",
            }
        raise
    local_db.audit("shipper_shared_delete", shipper_id, "")
    return {"status": "ok"}


def create(customs_code: str, shipper_name: str, user_token: str | None, rules_dir: Path) -> dict:
    """화주 추가: 공유 표가 id·가명을 정하고 → 이 PC 사본에 같은 id로 만든다.
    공유 표가 아직 없으면(마이그레이션 적용 전) 지금처럼 이 PC에서만 만든다."""
    from app.a4_settings.shippers import service

    if not user_token:  # 로그인 끈 개발 모드·테스트: 지금처럼 이 PC에서만
        return service.create_shipper(customs_code, shipper_name, rules_dir)

    # 새 화주는 모든 업무 규칙이 '미설정'으로 시작(12/08) — 다른 PC에도 같은 미설정 목록이 가게
    unset = sorted(
        set(service.rule_index(service.catalog(rules_dir))) - never_unset_keys(rules_dir)
    )
    try:
        made = public_db.create_shipper(
            customs_code, shipper_name, user_token, created_by="program", unset=unset
        )
    except AppError as e:
        if e.code in {"shared_not_ready", "pepper_not_set", "supabase_not_set"}:
            log.info("shared shippers not ready (%s): local only", e.code)
            return service.create_shipper(customs_code, shipper_name, rules_dir)
        if e.code in _offline_codes():
            raise AppError(
                "shared_offline",
                "화주 추가는 Supabase에 연결돼야 합니다(팀원 PC와 화주 번호가 겹치지 않게). 연결 후 다시 시도해 주세요.",
                503,
            ) from None
        raise
    if made["existing"]:
        pull(user_token, force=True)
        raise AppError(
            "exists", "이미 등록된 화주입니다(다른 PC에서 추가). 화주 목록에서 고르세요.", 409
        )
    out = service.create_shipper(
        customs_code,
        shipper_name,
        rules_dir,
        shared_id=made["shipper_id"],
        shared_alias=made["alias"],
    )
    with registry.locked():
        store = overrides.load()
        entry = store["shippers"].get(made["shipper_id"])
        if isinstance(entry, dict):
            entry[REV] = 1  # create_shipper 함수가 revision 1 설정 줄을 같이 만든다
            overrides.save(store)
    return out
