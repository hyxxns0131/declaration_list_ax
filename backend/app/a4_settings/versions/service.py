"""기업 설정 버전 기록 — 설정 저장 때 부르기·바뀐 설정 뽑기. 담당: JUJ [신규] A4-2 (AGENTS 5-6, 규칙 버전 기준 확정 12/03)

저장은 PM core(app.core.storage.rule_versions)를 쓴다. 버전 기록이 실패해도 기업 설정 저장은 그대로 끝난다(5-6).
- 실제 규칙이 바뀔 때만, 바뀌기 직전에 한 번 기록한다(같은 설정으로 다시 저장하면 기록 없음).
- 한 줄 = 방금 끝난 규칙 기간: rules = 이전 규칙 전체, changed = 이번에 바뀐 설정 [{key, before, after}],
  snapshot = 새 규칙으로 재계산하기 전 마지막 결과물(A3 snapshot, LSY). 지금 규칙의 결과물은 다음 변경 때 기록된다.
- 시작 시각: 새 규칙의 시작 = 설정 저장이 성공한 시각(설정 항목 rules_since, 날짜·시·분·초·시간대 그대로).
  끝난 기간의 시작 = 그 기간 규칙을 저장한 시각(previous_rules_since).
  → core 표의 valid_from이 date라 Supabase에는 날짜만 들어간다(시각·시간대는 PC의 rules_since에만, KHS 변경 요청).
- 종료 날짜(valid_to): 담당자가 저장할 때 반드시 적는다(끝나는 기간의 마지막 날, 화면 기본값 오늘, HS 결정 12/04).
  비워 보내면 오늘 날짜로 넣는다. 기록 뒤 고치려면 지우지 않고 '마지막 날 수정' 한 줄을 추가한다(fix_end → core).
- 결과물(snapshot): 확인함·승인 행만 넣고 확정 안 된 행은 개수만(HS 결정 12/04 (가)). 저장 전 화면이 개수를 묻는다(unconfirmed).
- core가 아직 받지 못하는 기록은 건너뛰지 않고 PC에 보관한다(held.py, KHS 변경 요청):
  시작일 미상(버전 기록 전부터 쓰던 규칙 — 임의 날짜를 넣지 않음), 신규 화주(core가 A~Z 한 글자만 받음).
- 실명 없음: 실제 화주명 목록(mask_names)·화주 이름(display_name)·내부 id(shipper_id)는 규칙 기록에서 뺀다.
  화주는 core가 가명(A사 등)으로 적고, 화주명·연락처를 한 번 더 가리고 민감한 값도 뺀다.
- 행·확정 값(final_value)은 읽기만 한다. 설정 저장은 기존 행을 재계산하지 않는다(새 규칙은 새 행부터, router.py·engine 규칙 기간 함수).
"""

import logging
import re
from datetime import date

from app.a4_settings.shippers import overrides
from app.a4_settings.versions import held, held_fixes, ledger
from app.core.schema.shipper import ShipperSettings
from app.core.storage import rule_versions

log = logging.getLogger(__name__)

# 기록하지 않는 키: 실제 화주명 목록(AGENTS 0-3), 화주 이름·내부 id(화주는 가명 칸으로만, 규칙이 아님)
EXCLUDED_KEYS = frozenset({"mask_names", "display_name", "shipper_id"})
_CORE_SHIPPER = re.compile(r"^[A-Z]$")  # core pseudonym()이 받는 화주 id(A~Z 한 글자)
_ALIAS_NAME = re.compile(
    r"^[A-Z]{1,3}사$"
)  # 신규 화주 표시 가명(약칭 1~3자 + 사, shippers/identity.display_name)

# status
UNCHANGED = "unchanged"  # 규칙이 그대로 → 기록 없음
SAVED = "saved"  # Supabase에 추가됨
QUEUED = "queued"  # 연결 문제 → core가 PC에 보관, 다음 저장 때 올림
HELD = "held"  # core가 아직 못 받는 기록(시작일 미상·신규 화주) → PC에 보관(held.py)
FAILED = "failed"  # 형식·크기 등으로 기록 못 함
SNAPSHOT_FAILED = "snapshot_failed"  # 결과물을 받지 못해 기록 못 함
UNSUPPORTED_SHIPPER = "unsupported_shipper"  # (보기 전용) Supabase 기록을 읽을 수 없는 신규 화주

SAVED_NOTE = "이 설정은 이미 저장·적용됐습니다."
HELD_REASON_TEXT = {
    held.START_UNKNOWN: "시작일 미상(버전 기록 전부터 쓰던 규칙)",
    held.NEW_SHIPPER: "새로 추가한 화주",
}
MESSAGES = {
    UNCHANGED: "",
    SNAPSHOT_FAILED: "결과물을 읽지 못해 규칙 버전 기록을 남기지 못했습니다. " + SAVED_NOTE,
}


def rules_of(settings: ShipperSettings) -> dict:
    """순수 함수: 규칙 → 기록용 dict(JSON 값, 키 정렬, 기록하지 않는 키 제외)."""
    data = settings.model_dump(mode="json")
    return {k: data[k] for k in sorted(data) if k not in EXCLUDED_KEYS}


def changed_list(before: dict, after: dict) -> list[dict]:
    """순수 함수: 바뀐 설정 [{key, before, after}](core 표 changed 칸 형식). 한쪽에 없는 키는 None."""
    return [
        {"key": k, "before": before.get(k), "after": after.get(k)}
        for k in sorted(set(before) | set(after))
        if k not in before or k not in after or before[k] != after[k]
    ]


def check_valid_to(valid_to: str | None, previous_rules_since: str | None) -> str | None:
    """종료 날짜 검사(설정 저장 전). 문제가 있으면 이유, 없으면 None.
    형식 YYYY-MM-DD, 끝나는 기간의 시작일보다 앞이면 안 된다(core·표 check와 같은 규칙)."""
    if not valid_to:
        return None
    try:
        end = date.fromisoformat(valid_to)
    except ValueError:
        return "종료 날짜는 YYYY-MM-DD 형식이어야 합니다."
    if previous_rules_since and end < date.fromisoformat(previous_rules_since[:10]):
        return f"종료 날짜가 이 규칙의 시작일({previous_rules_since[:10]})보다 앞입니다."
    return None


def _snapshot(shipper_id: str) -> dict:
    """기록용 결과물(A3 공개 함수, LSY): 확인함·승인 행만, 나머지는 개수만(HS 결정 12/04 (가)).
    함수 안에서 불러 import 순환을 피한다."""
    from app.a3_judge.snapshot.service import snapshot

    return snapshot(shipper_id, only_final=True)


def _current_snapshot(shipper_id: str) -> dict:
    """지금 보기용 결과물(전체 행, 저장 없음)."""
    from app.a3_judge.snapshot.service import snapshot

    return snapshot(shipper_id)


def unconfirmed(shipper_id: str) -> dict:
    """설정 저장 전 경고(HS 결정 12/04 (가)): {count, total}. 확정 안 된 행은 버전 기록에 개수만 남는다."""
    from app.a3_judge.snapshot.service import unconfirmed as count

    return count(shipper_id)


def fix_end(shipper_id: str, version_id: int, valid_to: str, user_token: str | None) -> dict:
    """과거 버전의 마지막 날 고치기(HS 결정 12/04): 지우거나 고치지 않고 '마지막 날 수정' 한 줄을 추가한다(core)."""
    blocked = _unavailable(shipper_id, user_token)
    if blocked:
        return {"ok": False, "reason": blocked["message"]}
    return rule_versions.fix_valid_to(shipper_id, version_id, valid_to, user_token)


def fix_held_end(shipper_id: str, key: str, valid_to: str) -> dict:
    """PC 보관 기록의 마지막 날 고치기(HS 결정 12/04와 같은 방식, JUJ): 보관 원본은 그대로, 수정 한 줄을 PC에 덧붙인다.
    응답 모양은 fix_end(core fix_valid_to)와 같다 + local=True(이 PC에만, Supabase 연결 대기 — 저장 완료가 아님).
    시작일을 아는 기록은 시작일 이후만 받는다(시작일 미상이면 형식만)."""
    x = held.get(shipper_id, key)
    if not x:
        return {"ok": False, "reason": "이 PC에 그 보관 기록이 없습니다."}
    if not valid_to:
        return {"ok": False, "reason": "마지막 날을 적어 주세요."}
    bad = check_valid_to(valid_to, x.get("started_at"))
    if bad:
        return {"ok": False, "reason": bad}
    current = held_fixes.with_fixes(shipper_id, _held_item(x)).get("valid_to")
    if current == valid_to:
        return {"ok": True, "valid_to": valid_to, "unchanged": True, "local": True}
    held_fixes.add(shipper_id, key, valid_to)
    return {"ok": True, "valid_to": valid_to, "local": True}


def _status(status: str, message: str | None = None, **extra: object) -> dict:
    return {
        "status": status,
        "message": MESSAGES.get(status, "") if message is None else message,
        **extra,
    }


def record_change(
    shipper_id: str,
    before: ShipperSettings,
    after: ShipperSettings,
    previous_rules_since: str | None,
    user_token: str | None,
    valid_to: str | None = None,
) -> dict:
    """설정 저장이 끝난 뒤, 재계산 전에 부른다. 예외를 던지지 않는다(설정 저장은 이미 끝남, 5-6).
    응답: {status, message, version_no?, changed_keys?, held_key?}."""
    old, new = rules_of(before), rules_of(after)
    changed = changed_list(old, new)
    if not changed:
        return _status(UNCHANGED)
    keys = [c["key"] for c in changed]
    try:  # 당시 규칙 조회(rules_at)용 PC 장부 — 버전 기록·결과물 묶음 성공 여부와 무관하게 남긴다
        ledger.append(
            shipper_id,
            started_at=previous_rules_since,
            ended_at=(overrides.entry(shipper_id) or {}).get("rules_since"),
            rules=old,
        )
    except Exception:
        log.warning("rule period ledger failed: %s", shipper_id)
    try:
        snap = _snapshot(shipper_id)  # 재계산 전 = 끝난 규칙 기간의 마지막 결과물
    except Exception:
        log.warning("rule version snapshot failed: %s", shipper_id)
        return _status(SNAPSHOT_FAILED, changed_keys=keys)

    reasons = []
    if not _CORE_SHIPPER.match(shipper_id):
        reasons.append(held.NEW_SHIPPER)
    if not previous_rules_since:
        reasons.append(held.START_UNKNOWN)
    if reasons:
        try:
            alias = before.display_name if _ALIAS_NAME.match(before.display_name or "") else None
            if _CORE_SHIPPER.match(shipper_id):
                alias = rule_versions.pseudonym(shipper_id)
            item = held.add(
                shipper_id,
                pseudonym=alias,
                reasons=reasons,
                started_at=previous_rules_since,
                valid_to=valid_to or None,
                changed=changed,
                rules=old,
                snapshot=snap,
            )
        except Exception:
            log.warning("rule version hold failed: %s", shipper_id)
            return _status(
                FAILED,
                "규칙 버전 기록을 PC에 보관하지 못했습니다. " + SAVED_NOTE,
                changed_keys=keys,
            )
        why = "·".join(HELD_REASON_TEXT[r] for r in reasons)
        msg = f"{why}이라 Supabase 기록 형식이 아직 없어 이 PC에 보관했습니다(규칙·결과물 보관됨). {SAVED_NOTE}"
        return _status(HELD, msg, changed_keys=keys, held_key=item["key"])

    valid_from = previous_rules_since[:10]  # type: ignore[index]  # core 표는 date: 날짜만(시각은 rules_since에)
    res = rule_versions.save_version(
        shipper_id,
        name=rule_versions.default_name(shipper_id, valid_from, valid_to or None),
        valid_from=valid_from,
        valid_to=valid_to or None,
        changed=changed,
        rules=old,
        snapshot=snap,
        user_token=user_token,
    )
    reason = str(res.get("reason", ""))
    if res.get("ok"):
        return _status(SAVED, "", version_no=res.get("version_no"), changed_keys=keys)
    if res.get("queued"):
        return _status(QUEUED, f"{reason} {SAVED_NOTE}".strip(), changed_keys=keys)
    return _status(FAILED, f"{reason} {SAVED_NOTE}".strip(), changed_keys=keys)


# ── 버전 보기(읽기 전용, ⑤ 버전 선택 화면 12/03) ──
# 과거 기록은 core list_versions·get_version으로 읽기만 한다. 현재 작업 데이터(설정·행)에 쓰지 않는다.
# 한계: core는 '기록 0건'과 '조회 실패(오프라인·로그인 만료·Supabase 오류)'를 같은 빈 값으로 돌려준다.
#   → 빈 목록은 'empty_or_unreachable'(기록 없음으로 단정하지 않음), 못 읽은 버전은 'not_loaded'.
#   로그인 정보·Supabase 설정이 없는 것처럼 이쪽에서 알 수 있는 경우만 'unavailable'로 따로 알린다.
OK = "ok"
UNAVAILABLE = "unavailable"
EMPTY_OR_UNREACHABLE = "empty_or_unreachable"
NOT_LOADED = "not_loaded"

VIEW_MESSAGES = {
    UNSUPPORTED_SHIPPER: "새로 추가한 화주의 기록은 Supabase 형식이 아직 없어 이 PC에 보관됩니다(아래 '이 PC에 보관').",
    "no_supabase": "Supabase 연결 설정이 없어 규칙 버전 기록을 읽을 수 없습니다.",
    "no_token": "Supabase 로그인 정보가 없어 규칙 버전 기록을 읽을 수 없습니다. 다시 로그인해 주세요.",
    EMPTY_OR_UNREACHABLE: "불러온 규칙 버전 기록이 없습니다. 아직 기록이 없거나, 연결·로그인 문제로 "
    "조회에 실패했을 수 있습니다(지금은 둘을 구분할 수 없습니다).",
    NOT_LOADED: "이 버전 기록을 불러오지 못했습니다. 없는 기록이거나 연결·로그인 문제로 조회에 실패했을 수 "
    "있습니다(지금은 둘을 구분할 수 없습니다).",
}

# valid_to = 마지막 날(수정 줄이 있으면 가장 최근 수정 값), valid_to_original = 처음 기록한 값,
# valid_to_fixes = 수정 이력[{valid_to, created_at}] (HS 결정 12/04, core list_versions가 붙여 준다)
_LIST_KEYS = (
    "id",
    "version_no",
    "name",
    "valid_from",
    "valid_to",
    "valid_to_original",
    "valid_to_fixes",
    "changed",
    "created_at",
)


def _unavailable(shipper_id: str, user_token: str | None) -> dict | None:
    """이쪽에서 알 수 있는 '읽을 수 없음' 이유. 없으면 None."""
    from app.core.config import get_settings

    if not _CORE_SHIPPER.match(shipper_id):
        return {
            "status": UNSUPPORTED_SHIPPER,
            "message": VIEW_MESSAGES[UNSUPPORTED_SHIPPER],
        }  # 보관 기록은 따로 보임
    s = get_settings()
    if not s.supabase_url or not s.supabase_anon_key:
        return {"status": UNAVAILABLE, "message": VIEW_MESSAGES["no_supabase"]}
    if not user_token:
        return {"status": UNAVAILABLE, "message": VIEW_MESSAGES["no_token"]}
    return None


def _held_item(x: dict) -> dict:
    return {
        "key": x.get("key"),
        "pseudonym": x.get("pseudonym"),
        "reasons": x.get("reasons", []),
        "started_at": x.get("started_at"),
        "start_unknown": bool(x.get("start_unknown")),
        "valid_to": x.get("valid_to"),
        "changed": x.get("changed", []),
        "held_at": x.get("held_at"),
    }


def list_view(shipper_id: str, user_token: str | None) -> dict:
    """버전 목록(최신 먼저, 규칙·결과물 본문 없음). pending_count = 이 PC에 보관 중인(아직 못 올린) 기록 수(모든 화주).
    held = core가 아직 못 받아 이 PC에 보관한 이 화주의 기록(시작일 미상·신규 화주). Supabase 조회와 상관없이 보인다."""
    base = {
        "versions": [],
        "pending_count": rule_versions.pending_count(),
        "held": [
            held_fixes.with_fixes(shipper_id, _held_item(x)) for x in held.for_shipper(shipper_id)
        ],
    }
    blocked = _unavailable(shipper_id, user_token)
    if blocked:
        return {**base, **blocked}
    rows = rule_versions.list_versions(shipper_id, user_token)
    if not rows:
        return {
            **base,
            "status": EMPTY_OR_UNREACHABLE,
            "message": VIEW_MESSAGES[EMPTY_OR_UNREACHABLE],
        }
    versions = [{k: r.get(k) for k in _LIST_KEYS} for r in rows]
    return {**base, "status": OK, "message": "", "versions": versions}


def version_view(shipper_id: str, version_id: int, user_token: str | None) -> dict:
    """과거 버전 하나(기간·바뀐 설정·규칙 전체·결과물). 다른 화주의 기록이면 보여 주지 않는다."""
    blocked = _unavailable(shipper_id, user_token)
    if blocked:
        return {**blocked, "version": None}
    row = rule_versions.get_version(version_id, user_token)
    if not row or row.get("shipper") != rule_versions.pseudonym(shipper_id):
        return {"status": NOT_LOADED, "message": VIEW_MESSAGES[NOT_LOADED], "version": None}
    keep = (*_LIST_KEYS, "rules", "snapshot")
    return {"status": OK, "message": "", "version": {k: row.get(k) for k in keep}}


def held_view(shipper_id: str, key: str) -> dict:
    """PC에 보관한 기록 하나(읽기 전용)."""
    x = held.get(shipper_id, key)
    if not x:
        return {
            "status": NOT_LOADED,
            "message": "이 PC에 그 보관 기록이 없습니다.",
            "version": None,
        }
    return {
        "status": OK,
        "message": "",
        "version": held_fixes.with_fixes(
            shipper_id,
            {**_held_item(x), "rules": x.get("rules", {}), "snapshot": x.get("snapshot", {})},
        ),
    }


def current_view(shipper_id: str, rules: ShipperSettings, rules_since: str | None) -> dict:
    """현재 보기: 지금 적용 중인 규칙 + 지금 결과물(A3 snapshot, 저장 없음). 결과물을 못 읽으면 snapshot=None."""
    try:
        snap: dict | None = _current_snapshot(shipper_id)
        status, message = OK, ""
    except Exception:
        log.warning("current snapshot failed: %s", shipper_id)
        snap, status, message = (
            None,
            SNAPSHOT_FAILED,
            "지금 결과물을 읽지 못했습니다. 잠시 뒤 다시 시도해 주세요.",
        )
    return {
        "status": status,
        "message": message,
        "rules_since": rules_since,  # 지금 규칙이 적용되기 시작한 시각(버전 기록 전부터면 None)
        "rules": rules_of(rules),
        "snapshot": snap,
    }
