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
- 미설정(12/09): 새 화주는 규칙이 '미설정'으로 시작한다. 미설정 키는 값이 None이라 '명시적으로 비움(None)'과 구분되지
  않으므로 기록 규칙에 미설정 키 목록(UNSET_RECORD_KEY)을 함께 남기고, 비교도 이 목록을 포함한다(미설정 → 값 정함 = 규칙 변경).
  미설정이 남아 처리 결과가 없는 기간(행 0개)은 결과물 대신 '결과물 없음' 표시(empty_reason=no_rows, 개수 0)를 남긴다.
  기본값·가짜 결과물로 채우지 않는다. 행이 있는데 결과물을 못 만들면(미설정·조회 오류) 규칙은 기록하고 결과물 칸은 비운 채
  '결과물 미기록'과 이유(settings_incomplete·snapshot_error)를 남긴다 — 버전 기록을 빠뜨리지 않고, 완료로도 보이지 않는다(12/09).
- PC 보관 파일 쓰기 실패: 몇 번 더 쓰고, 그래도 못 쓰면 대기 파일에 두었다가 다음 저장 때 먼저 쓴다(held.py). 그동안은 '아직 기록 못 함(대기 중)'.
- 행·확정 값(final_value)은 읽기만 한다. 설정 저장은 기존 행을 재계산하지 않는다(새 규칙은 새 행부터, router.py·engine 규칙 기간 함수).
"""

import logging
import re
from datetime import date

from app.a4_settings.shippers import overrides
from app.a4_settings.versions import held, ledger, naming
from app.core.schema.shipper import ShipperSettings
from app.core.storage import rule_versions

log = logging.getLogger(__name__)

# 기록하지 않는 키: 실제 화주명 목록(AGENTS 0-3), 화주 이름·내부 id(화주는 가명 칸으로만, 규칙이 아님)
# shipper_notes: 화주별 특이사항 메모(규칙 아님) — 메모만 고쳐도 새 버전·새 규칙 기간이 생기지 않게(12/07)
EXCLUDED_KEYS = frozenset(
    {"mask_names", "display_name", "shipper_id", "shipper_notes", "color_skip_on_top"}
)  # 규칙이 아닌 키(메모·화면 배치 color_skip_on_top 12/08)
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
SNAPSHOT_FAILED = "snapshot_failed"  # 지금 보기에서 결과물을 읽지 못함(기록 때는 규칙만 남기고 result_missing으로 알린다, 12/09)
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
# 기록 규칙 안의 미설정 키 목록(미설정이 있을 때만 넣는다 → 기존 화주 기록 모양은 그대로, 12/09)
UNSET_RECORD_KEY = "unset_keys"
NO_ROWS = "no_rows"  # 결과물 없음: 이 화주에 처리한 검역이력 행이 없음(미설정이 남아 처리 전)
# 결과물 미기록: 행은 있는데 미설정 때문에 결과물(검역이력·품목사항)을 만들 수 없음(12/09).
# 규칙 버전은 그대로 남기고(기록 누락 방지) 결과물 칸은 비운 채 이유·정할 항목·행 수를 함께 적는다(가짜 값 없음).
SETTINGS_INCOMPLETE = "settings_incomplete"
SNAPSHOT_ERROR = (
    "snapshot_error"  # 결과물 조회 오류(DB 읽기 실패 등) — 규칙만 기록하고 결과물은 비움(12/09)
)
SNAPSHOT_ERROR_TEXT = (
    "결과물은 기록하지 못함: 저장할 때 검역이력 결과물을 읽지 못했습니다(조회 오류)"
)
HELD_PENDING_MESSAGE = (
    "규칙 버전을 아직 기록하지 못했습니다: 이 PC 보관 파일에 쓰지 못해 대기 중입니다(대기 {n}건). "
    "다음 저장 때 먼저 다시 씁니다. {kept} "
)
HELD_PENDING_KEPT = "대기 기록은 대기 파일에 남아 프로그램을 다시 켜도 유지됩니다."
HELD_PENDING_MEMORY = "대기 파일에도 쓰지 못해 프로그램을 끄면 대기 기록이 사라집니다."
RESULT_MISSING_TEXT = (
    "결과물은 기록하지 못함: 미설정 항목이 남아 검역이력 {rows}행을 결과물로 만들 수 없었습니다"
    "(정할 항목: {labels})"
)


def rules_of(settings: ShipperSettings, unset: list[str] | set[str] | tuple[str, ...] = ()) -> dict:
    """순수 함수: 규칙 → 기록용 dict(JSON 값, 키 정렬, 기록하지 않는 키 제외).
    unset = 미설정 키(새 화주). 있으면 그 키 값은 None으로, 목록은 UNSET_RECORD_KEY로 함께 남긴다(12/09)."""
    data = settings.model_dump(mode="json")
    out = {k: data[k] for k in sorted(data) if k not in EXCLUDED_KEYS}
    keys = sorted(str(k) for k in unset if str(k) not in EXCLUDED_KEYS)
    if keys:
        out.update({k: None for k in keys})
        out[UNSET_RECORD_KEY] = keys
    return out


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


def no_rows_snapshot(only_final: bool) -> dict:
    """순수 함수: '결과물 없음' 표시(행 0개). 결과 칸(history·item_sheet)은 비우고 개수만 0 — 가짜 행을 만들지 않는다."""
    counts: dict = {"rows": 0, "declarations": 0}
    if only_final:
        counts.update({"unconfirmed": 0, "only_final": True})
    return {"empty_reason": NO_ROWS, "counts": counts, "history": None, "item_sheet": None}


def incomplete_snapshot(
    only_final: bool, total: int, unconfirmed_rows: int, labels: list[str]
) -> dict:
    """순수 함수: '결과물 미기록' 표시(행은 있는데 미설정 때문에 결과물을 못 만듦).
    결과 칸은 비우고, 기록하지 못한 행 수·정할 항목을 남긴다(가짜 행·기본값을 만들지 않는다)."""
    counts: dict = {"rows": 0, "declarations": 0, "not_recorded_rows": total}
    if only_final:
        counts.update({"unconfirmed": unconfirmed_rows, "only_final": True})
    return {
        "empty_reason": SETTINGS_INCOMPLETE,
        "unset_labels": list(labels),
        "counts": counts,
        "history": None,
        "item_sheet": None,
    }


def _guarded(shipper_id: str, only_final: bool) -> dict:
    """A3 결과물(LSY snapshot). 미설정 때문에 못 만들면: 행이 없으면 '결과물 없음', 있으면 '결과물 미기록'.
    그 밖의 오류(조회 실패 등)는 그대로 던진다(부르는 쪽이 snapshot_failed로 알림)."""
    from app.a3_judge.snapshot.service import snapshot, unconfirmed
    from app.a4_settings.engine.service import SettingsIncomplete, rule_labels, unset_keys

    try:
        return snapshot(shipper_id, only_final=only_final)
    except SettingsIncomplete:
        n = unconfirmed(shipper_id)  # 행 수 세기는 규칙 없이 된다
        if n["total"] == 0:  # 행 0개 = 처리 결과 없음(조회 오류 아님)
            return no_rows_snapshot(only_final)
        labels = rule_labels(unset_keys(shipper_id))
        return incomplete_snapshot(only_final, n["total"], n["count"], labels)


def error_snapshot(only_final: bool, error: Exception) -> dict:
    """순수 함수: '결과물 조회 실패' 표시. 결과 칸은 비우고 오류 종류(이름)만 남긴다(내용·서류 값은 넣지 않음)."""
    counts: dict = {"rows": 0, "declarations": 0}
    if only_final:
        counts["only_final"] = True
    return {
        "empty_reason": SNAPSHOT_ERROR,
        "error": type(error).__name__,
        "counts": counts,
        "history": None,
        "item_sheet": None,
    }


def result_missing_text(snap: dict) -> str:
    """'결과물 미기록'이면 화면·기록에 보일 한 줄, 아니면 빈 글자."""
    if snap.get("empty_reason") == SNAPSHOT_ERROR:
        return SNAPSHOT_ERROR_TEXT
    if snap.get("empty_reason") != SETTINGS_INCOMPLETE:
        return ""
    rows = (snap.get("counts") or {}).get("not_recorded_rows", 0)
    return RESULT_MISSING_TEXT.format(
        rows=rows, labels=", ".join(snap.get("unset_labels") or []) or "-"
    )


def _snapshot(shipper_id: str) -> dict:
    """기록용 결과물(A3 공개 함수, LSY): 확인함·승인 행만, 나머지는 개수만(HS 결정 12/04 (가)).
    함수 안에서 불러 import 순환을 피한다."""
    return _guarded(shipper_id, only_final=True)


def _current_snapshot(shipper_id: str) -> dict:
    """지금 보기용 결과물(전체 행, 저장 없음)."""
    return _guarded(shipper_id, only_final=False)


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
    before_unset: list[str] | tuple[str, ...] = (),
    after_unset: list[str] | tuple[str, ...] = (),
) -> dict:
    """설정 저장이 끝난 뒤, 재계산 전에 부른다. 예외를 던지지 않는다(설정 저장은 이미 끝남, 5-6).
    before_unset·after_unset = 저장 직전·직후 미설정 키(새 화주, 12/09). 기록 규칙·비교에 함께 넣는다.
    응답: {status, message, version_no?, changed_keys?, held_key?, no_result?}."""
    try:  # 앞서 못 쓴 PC 보관 기록이 있으면 먼저 쓴다(바뀐 설정이 없는 저장이어도)
        held.flush_pending()
    except Exception:
        log.warning("held pending flush failed")
    old, new = rules_of(before, before_unset), rules_of(after, after_unset)
    changed = changed_list(old, new)
    if not changed:
        return _status(UNCHANGED)
    keys = [c["key"] for c in changed]
    try:  # 당시 규칙 조회(rules_at)용 PC 장부 — 버전 기록·결과물 묶음 성공 여부와 무관하게 남긴다
        ledger.append(
            shipper_id,
            started_at=previous_rules_since,
            ended_at=(overrides.entry(shipper_id) or {}).get("rules_since"),
            rules=rules_of(before),  # 당시 규칙 조회용(미설정 목록 없이, 미설정 키는 None)
        )
    except Exception:
        log.warning("rule period ledger failed: %s", shipper_id)
    try:
        snap = _snapshot(shipper_id)  # 재계산 전 = 끝난 규칙 기간의 마지막 결과물
    except (
        Exception
    ) as e:  # 조회 오류여도 규칙 기록은 빠뜨리지 않는다(결과물은 비우고 '조회 실패' 표시, 12/09)
        log.warning("rule version snapshot failed: %s (%s)", shipper_id, type(e).__name__)
        snap = error_snapshot(True, e)
    no_result = snap.get("empty_reason") == NO_ROWS
    missing = result_missing_text(
        snap
    )  # 행은 있는데 결과물을 못 만듦 → 규칙만 기록하고 그 사실을 알린다
    result_missing = snap.get("empty_reason") if (no_result or missing) else None

    # PC 보관은 core 형식이 없는 새 화주만(12/05). 기본 화주의 시작일 미상은 core가 받는다
    # (마이그레이션 20261204000000_rule_versions_v2: start_unknown, valid_from 비움) → core가 정한 번호가 그대로 이름에 쓰인다.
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
        except held.PendingWrite as e:
            log.warning("rule version hold pending: %s", shipper_id)
            return _status(
                FAILED,
                HELD_PENDING_MESSAGE.format(
                    n=e.count, kept=HELD_PENDING_KEPT if e.durable else HELD_PENDING_MEMORY
                )
                + SAVED_NOTE,
                changed_keys=keys,
                pending=e.count,
                pending_kept=e.durable,
                result_missing=result_missing,
            )
        except Exception:
            log.warning("rule version hold failed: %s", shipper_id)
            return _status(
                FAILED,
                "규칙 버전 기록을 PC에 보관하지 못했습니다. " + SAVED_NOTE,
                changed_keys=keys,
            )
        why = "·".join(HELD_REASON_TEXT[r] for r in reasons)
        if missing:
            kept = f"규칙만 보관됨. {missing}"
        elif no_result:
            kept = "규칙 보관됨, 처리한 행이 없어 결과물 없음"
        else:
            kept = "규칙·결과물 보관됨"
        # 사유 뒤 조사를 붙이지 않는다('화주이라'처럼 어색해지지 않게, 12/09)
        msg = f"{why}: Supabase 기록 형식이 아직 없어 이 PC에 보관했습니다({kept}). {SAVED_NOTE}"
        label = _held_named(shipper_id, _held_item(item))[
            "label"
        ]  # 버전 보기·엑셀 이름과 같다(12/05)
        return _status(
            HELD,
            msg,
            changed_keys=keys,
            held_key=item["key"],
            label=label,
            no_result=no_result,
            result_missing=result_missing,
        )

    # core 표는 date: 날짜만(시각은 rules_since에). 시작일 미상이면 None → core가 start_unknown으로 올린다(임의 날짜 없음)
    valid_from = previous_rules_since[:10] if previous_rules_since else None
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
        no = res.get("version_no")
        label = None
        if isinstance(no, int):  # 버전 보기·엑셀 이름과 같은 이름(core 번호만, 12/05)
            label = _version_named(
                shipper_id,
                {"version_no": no, "valid_from": valid_from, "valid_to": valid_to or None},
            )["label"]
        return _status(
            SAVED,
            missing,
            version_no=no,
            changed_keys=keys,
            label=label,
            result_missing=result_missing,
        )
    lead = f"{missing}. " if missing else ""  # 보관함·실패 안내에도 결과물 미기록을 함께(12/09)
    if res.get("queued"):
        return _status(
            QUEUED,
            f"{lead}{reason} {SAVED_NOTE}".strip(),
            changed_keys=keys,
            result_missing=result_missing,
        )
    return _status(
        FAILED,
        f"{lead}{reason} {SAVED_NOTE}".strip(),
        changed_keys=keys,
        result_missing=result_missing,
    )


# ── 버전 보기(읽기 전용, ⑤ 버전 선택 화면 12/03) ──
# 과거 기록은 core list_versions·get_version으로 읽기만 한다. 현재 작업 데이터(설정·행)에 쓰지 않는다.
# 한계: core는 '기록 0건'과 '조회 실패(오프라인·로그인 만료·Supabase 오류)'를 같은 빈 값으로 돌려준다.
#   → 빈 목록은 'empty_or_unreachable'(기록 없음으로 단정하지 않음), 못 읽은 버전은 'not_loaded'.
#   로그인 정보·Supabase 설정이 없는 것처럼 이쪽에서 알 수 있는 경우만 'unavailable'로 따로 알린다.
OK = "ok"
UNAVAILABLE = "unavailable"
EMPTY_OR_UNREACHABLE = "empty_or_unreachable"  # 예전 응답 값(지금 목록은 아래 둘로 나눈다, 12/05)
EMPTY = "empty"  # 조회는 됐고 기록이 0건(core list_versions_checked ok + 빈 목록)
UNREACHABLE = "unreachable"  # 연결·로그인 만료·Supabase 오류로 목록을 못 읽음
NOT_LOADED = "not_loaded"

VIEW_MESSAGES = {
    UNSUPPORTED_SHIPPER: "새로 추가한 화주의 기록은 Supabase 형식이 아직 없어 이 PC에 보관됩니다(아래 '이 PC에 보관').",
    "no_supabase": "Supabase 연결 설정이 없어 규칙 버전 기록을 읽을 수 없습니다.",
    "no_token": "Supabase 로그인 정보가 없어 규칙 버전 기록을 읽을 수 없습니다. 다시 로그인해 주세요.",
    EMPTY_OR_UNREACHABLE: "불러온 규칙 버전 기록이 없습니다. 아직 기록이 없거나, 연결·로그인 문제로 "
    "조회에 실패했을 수 있습니다(지금은 둘을 구분할 수 없습니다).",
    EMPTY: "아직 기록된 규칙 버전이 없습니다(Supabase 조회는 정상).",
    UNREACHABLE: "규칙 버전 기록을 읽지 못했습니다(연결·로그인·Supabase 문제). 기록이 없다는 뜻이 아닙니다.",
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


# ── 버전 이름 = 검역이력 엑셀 이름(회의 결정 12/05, naming.py) ──
def _pseudo(shipper_id: str, fallback: str | None = None) -> str:
    """표시 가명: 기본 화주는 core pseudonym(A사), 새 화주는 보관 기록·설정의 가명(C사). 실명은 쓰지 않는다."""
    if _CORE_SHIPPER.match(shipper_id):
        return rule_versions.pseudonym(shipper_id)
    if fallback and _ALIAS_NAME.match(fallback):
        return fallback
    return f"{shipper_id}사"


def _named(item: dict, label: str) -> dict:
    return {**item, "label": label, "filename": naming.filename(label)}


def _version_named(shipper_id: str, item: dict) -> dict:
    """Supabase 기록 이름: core version_no만 쓴다(PC 보관 기록 수와 무관 → 다른 PC·재조회·전송 뒤에도 같은 이름).
    마지막 날은 처음 기록한 값(valid_to_original)을 쓴다 → 예전 정정 줄이 있어도 파일 이름이 바뀌지 않는다."""
    no = item.get("version_no")
    number = no if isinstance(no, int) else None
    end = item["valid_to_original"] if "valid_to_original" in item else item.get("valid_to")
    label = naming.version_label(_pseudo(shipper_id), number, item.get("valid_from"), end)
    return {**_named(item, label), "number": number}


def _held_named(shipper_id: str, item: dict) -> dict:
    """PC 보관 기록 이름: 고정 식별자(보관 key)를 쓴다 → Supabase 번호와 섞이지 않고, 기록이 늘어도 이름이 그대로."""
    pseudo = _pseudo(shipper_id, item.get("pseudonym"))
    label = naming.held_label(
        pseudo, str(item.get("key") or ""), item.get("started_at"), item.get("valid_to")
    )
    return {**_named(item, label), "number": None}


def current_label(shipper_id: str, display_name: str | None, rules_since: str | None) -> str:
    return naming.version_label(_pseudo(shipper_id, display_name), None, rules_since, None)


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
        "held": [_held_named(shipper_id, _held_item(x)) for x in held.for_shipper(shipper_id)],
    }
    blocked = _unavailable(shipper_id, user_token)
    if blocked:
        return {**base, **blocked}
    got = rule_versions.list_versions_checked(
        shipper_id, user_token
    )  # 0건과 조회 실패를 나눠 준다(core)
    if not got.get("ok"):
        why = str(got.get("reason") or "")
        return {
            **base,
            "status": UNREACHABLE,
            "message": f"{VIEW_MESSAGES[UNREACHABLE]} {why}".strip(),
        }
    rows = got.get("rows") or []
    if not rows:
        return {**base, "status": EMPTY, "message": VIEW_MESSAGES[EMPTY]}
    # PC 보관 기록과 Supabase 기록을 같은 기록이라고 확인할 식별자가 없다(보관 key는 Supabase에 없음) → 합치지 않고 따로 보인다
    versions = [_version_named(shipper_id, {k: r.get(k) for k in _LIST_KEYS}) for r in rows]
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
    one = _version_named(shipper_id, {k: row.get(k) for k in keep})
    one["snapshot_note"] = naming.snapshot_note(one.get("snapshot"), past=True)
    return {"status": OK, "message": "", "version": one}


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
        "version": {
            **_held_named(shipper_id, _held_item(x)),
            "rules": x.get("rules", {}),
            "snapshot": x.get("snapshot", {}),
            "snapshot_note": naming.snapshot_note(x.get("snapshot"), past=True),
        },
    }


def current_view(shipper_id: str, rules: ShipperSettings, rules_since: str | None) -> dict:
    """현재 보기: 지금 적용 중인 규칙 + 지금 결과물(A3 snapshot, 저장 없음). 결과물을 못 읽으면 snapshot=None."""
    try:
        snap: dict | None = _current_snapshot(shipper_id)
        status, message = (
            OK,
            result_missing_text(snap),
        )  # 미설정으로 결과물을 못 만들면 그 이유를 함께
    except Exception:
        log.warning("current snapshot failed: %s", shipper_id)
        snap, status, message = (
            None,
            SNAPSHOT_FAILED,
            "지금 결과물을 읽지 못했습니다. 잠시 뒤 다시 시도해 주세요.",
        )
    label = current_label(shipper_id, rules.display_name, rules_since)
    return {
        **_named({}, label),
        "status": status,
        "message": message,
        "rules_since": rules_since,  # 지금 규칙이 적용되기 시작한 시각(버전 기록 전부터면 None)
        "rules": rules_of(rules),
        "snapshot": snap,
        "snapshot_note": naming.snapshot_note(snap, past=False),
    }


# ── 검역이력 엑셀 내려받기(회의 결정 12/05): 파일 이름 = 화면 버전 이름 + .xlsx ──
# 과거 버전은 그 기록에 보관된 결과물(snapshot.history)로만 만든다 — 지금 행을 다시 읽지 않는다.
NO_HISTORY = "no_history"
NO_HISTORY_MESSAGE = "이 기록에는 검역이력 결과물이 없어 엑셀을 만들 수 없습니다."


def _xlsx_of(view: dict) -> tuple[str, bytes]:
    from app.core.errors import AppError

    one = view.get("version") if "version" in view else view
    if view.get("status") != OK or not one:
        raise AppError(
            view.get("status") or NOT_LOADED, view.get("message") or VIEW_MESSAGES[NOT_LOADED], 404
        )
    data = naming.history_xlsx(one.get("snapshot"), one.get("snapshot_note", ""))
    if data is None:
        raise AppError(NO_HISTORY, NO_HISTORY_MESSAGE, 404)
    return one["filename"], data


def version_xlsx(shipper_id: str, version_id: int, user_token: str | None) -> tuple[str, bytes]:
    return _xlsx_of(version_view(shipper_id, version_id, user_token))


def held_xlsx(shipper_id: str, key: str) -> tuple[str, bytes]:
    return _xlsx_of(held_view(shipper_id, key))


def current_xlsx(
    shipper_id: str, rules: ShipperSettings, rules_since: str | None
) -> tuple[str, bytes]:
    return _xlsx_of(current_view(shipper_id, rules, rules_since))
