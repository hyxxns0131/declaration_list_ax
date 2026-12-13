"""당시 규칙 조회 rules_at(shipper_id, since) — 행·신고건의 규칙 기간(rule_since)에 실제로 적용되던 규칙 전체. 담당: JUJ (12/04)

공개 진입점은 a4_settings/engine/service.rules_at (다른 영역은 그것만 import).

규칙(규칙 버전 관리 기준 12/03, AGENTS 5-6):
- since가 지금 기간이면 지금 적용 규칙(get_rules). since=None이고 규칙을 한 번도 바꾸지 않았으면 그것도 지금 규칙(초기 기간 = 지금).
- 과거 기간이면 보관된 당시 규칙만 돌려준다. 못 찾으면 **지금 규칙이나 default.json으로 대신하지 않는다**(rules=None).
- 찾는 순서: ① PC 규칙 기간 장부(ledger, 시작 시각 정확히 일치) ② PC 임시 보관 기록(held, 시작 시각 정확히 일치)
  ③ Supabase rule_versions(core list_versions·get_version, 읽기만). ③은 시작일이 날짜뿐이라 확정하지 않는다(date_only·ambiguous).
- core는 Supabase '0건'과 '조회 실패'를 같은 빈 값으로 돌려준다 → 'not_found_or_unreachable'로 구분해 알린다(KHS 요청 E).
- core 보관함(rule_versions_pending.jsonl)은 core 공개 읽기 함수가 없어 직접 읽지 않는다 → detail.pending_count로만 알린다(KHS 요청).

호출하는 쪽(LSY 품목사항 등) 사용법:
    r = rules_at(shipper_id, decl.rule_since, user_token=token)
    if r.ok:   settings = r.rules          # status = current | past
    else:      보류 + r.message("당시 규칙 확인 필요: …")  # 지금 규칙으로 대신 만들지 않는다
"""

from typing import Literal

from pydantic import BaseModel, Field

from app.a4_settings.versions import held, ledger
from app.core.schema.shipper import ShipperSettings
from app.core.storage import rule_versions

# 상태 — rules는 ok(current·past)일 때만 채운다
CURRENT = "current"  # 지금 기간 → 지금 적용 규칙
PAST = "past"  # 과거 기간 → PC 장부·보관 기록에서 시작 시각이 정확히 맞는 당시 규칙
NOT_FOUND = "not_found"  # 찾을 수 있는 곳을 모두 봤고 기록이 없다(Supabase에는 있을 수 없는 기간: 초기 기간·신규 화주)
NOT_FOUND_OR_UNREACHABLE = (
    "not_found_or_unreachable"  # Supabase가 빈 값 — 0건인지 조회 실패인지 core가 구분 못 함
)
UNAVAILABLE = "unavailable"  # Supabase를 봐야 하는데 읽을 수 없음(로그인 토큰·Supabase 설정 없음)
DATE_ONLY = (
    "date_only"  # Supabase에 시작 날짜만 맞는 기록 1건 — 같은 날 다른 기간일 수 있어 확정하지 않음
)
AMBIGUOUS = "ambiguous"  # Supabase에 시작 날짜가 같은 기록이 여러 건
INCOMPLETE = "incomplete"  # 찾았지만 규칙 일부가 없음(그 뒤 생긴 규칙 키·Supabase가 뺀 값) — 기본값으로 채우지 않음

Status = Literal[
    "current",
    "past",
    "not_found",
    "not_found_or_unreachable",
    "unavailable",
    "date_only",
    "ambiguous",
    "incomplete",
]
Source = Literal["current", "ledger", "held", "supabase"]

MESSAGES: dict[str, str] = {
    CURRENT: "지금 적용 중인 규칙입니다.",
    PAST: "그 규칙 기간에 적용되던 규칙입니다.",
    NOT_FOUND: "당시 규칙 확인 필요: 이 규칙 기간의 기록이 없습니다.",
    NOT_FOUND_OR_UNREACHABLE: "당시 규칙 확인 필요: Supabase에서 기록을 찾지 못했습니다(기록이 없거나 조회에 실패했을 수 있습니다).",
    UNAVAILABLE: "당시 규칙 확인 필요: 이 PC에 기록이 없고 Supabase를 읽을 수 없습니다(로그인·연결 설정 확인).",
    DATE_ONLY: "당시 규칙 확인 필요: Supabase 기록이 시작 날짜만 맞아 같은 기간인지 확정할 수 없습니다.",
    AMBIGUOUS: "당시 규칙 확인 필요: 시작 날짜가 같은 기록이 여러 건이라 고를 수 없습니다.",
    INCOMPLETE: "당시 규칙 확인 필요: 기록에 규칙 일부가 없습니다(기본값으로 채우지 않음).",
}


class RulesAt(BaseModel):
    """rules_at 결과. ok일 때만 rules가 있다."""

    status: Status
    rules: ShipperSettings | None = None  # get_rules와 같은 모양(내부 id·표시 이름은 지금 값)
    source: Source | None = None
    since: str | None = None  # 물어본 기간(행·신고건의 rule_since)
    current_since: str | None = None  # 지금 기간 시작 시각
    message: str = ""
    detail: dict = Field(default_factory=dict)  # 후보 버전 id·빠진 키·보관함 건수 등

    @property
    def ok(self) -> bool:
        return self.status in (CURRENT, PAST)


def _result(status: str, since: str | None, current: str | None, **kw: object) -> RulesAt:
    return RulesAt(
        status=status,  # type: ignore[arg-type]
        since=since,
        current_since=current,
        message=MESSAGES[status],
        **kw,  # type: ignore[arg-type]
    )


def _rebuild(
    shipper_id: str, stored: dict, now: ShipperSettings
) -> tuple[ShipperSettings | None, dict]:
    """보관된 규칙 dict → ShipperSettings. 지금 규칙 키 중 빠진 것·Supabase가 뺀 값이 있으면 (None, detail)."""
    from app.a4_settings.versions.service import EXCLUDED_KEYS, rules_of

    expected = set(rules_of(now))
    missing = sorted(k for k in expected if k not in stored)
    dropped = sorted(k for k, v in stored.items() if v == rule_versions.DROPPED)
    if missing or dropped:
        return None, {"missing_keys": missing, "dropped_keys": dropped}
    identity = {
        k: getattr(now, k) for k in EXCLUDED_KEYS if hasattr(now, k)
    }  # 이름·id는 규칙이 아님
    return ShipperSettings.model_validate({**stored, **identity, "shipper_id": shipper_id}), {}


def rules_at(shipper_id: str, since: str | None, user_token: str | None = None) -> RulesAt:
    """규칙 기간 since(행·신고건의 rule_since, None = 규칙 기록 전 초기 기간)에 실제로 적용되던 규칙.

    인자: shipper_id = 내부 화주 id(A, B, S0003 …), since = rule_since 문자열 그대로,
          user_token = 로그인 세션의 Supabase 토큰(request.state.session["remote_token"]). 없으면 Supabase는 보지 않는다.
    반환: RulesAt — .ok면 .rules 사용, 아니면 .status·.message로 '당시 규칙 확인 필요' 보류.
    예외를 던지지 않는다(읽기 실패는 상태로 알린다). Supabase에 쓰지 않는다.
    """
    from app.a4_settings.engine.service import current_rules_since, get_rules

    since = since or None
    current = current_rules_since(shipper_id)
    now = get_rules(shipper_id)
    if since == current:  # 지금 기간(둘 다 None = 규칙을 바꾼 적 없는 초기 기간)
        return _result(CURRENT, since, current, rules=now, source="current")

    # ① PC 장부, ② PC 임시 보관 기록 — 시작 시각이 정확히 같을 때만
    found: tuple[str, dict] | None = None
    rec = ledger.find(shipper_id, since)
    if rec is not None:
        found = ("ledger", rec)
    else:
        hit = next((x for x in held.for_shipper(shipper_id) if x.get("started_at") == since), None)
        if hit is not None:
            found = ("held", hit)
    if found:
        src, item = found
        rules, why = _rebuild(shipper_id, item.get("rules") or {}, now)
        if rules is None:
            return _result(INCOMPLETE, since, current, source=src, detail=why)  # type: ignore[arg-type]
        return _result(PAST, since, current, rules=rules, source=src)  # type: ignore[arg-type]

    pending = rule_versions.pending_count()
    # 초기 기간(시작 미상)·신규 화주는 Supabase 표에 들어갈 수 없다 → 더 찾을 곳 없음
    from app.a4_settings.versions.service import _CORE_SHIPPER

    if since is None or not _CORE_SHIPPER.match(shipper_id):
        return _result(NOT_FOUND, since, current, detail={"pending_count": pending})

    # ③ Supabase(읽기만) — 시작일이 날짜뿐이라 후보로만
    from app.core.config import get_settings

    s = get_settings()
    if not s.supabase_url or not s.supabase_anon_key or not user_token:
        return _result(UNAVAILABLE, since, current, detail={"pending_count": pending})
    day = since[:10]
    cands = [
        x
        for x in rule_versions.list_versions(shipper_id, user_token)
        if str(x.get("valid_from")) == day
    ]
    ids = [x.get("id") for x in cands]
    if not cands:
        return _result(
            NOT_FOUND_OR_UNREACHABLE,
            since,
            current,
            source="supabase",
            detail={"pending_count": pending},
        )
    if len(cands) > 1:
        return _result(AMBIGUOUS, since, current, source="supabase", detail={"candidate_ids": ids})
    full = rule_versions.get_version(int(ids[0]), user_token)  # type: ignore[arg-type]
    if not full:
        return _result(
            NOT_FOUND_OR_UNREACHABLE,
            since,
            current,
            source="supabase",
            detail={"candidate_ids": ids},
        )
    _, why = _rebuild(shipper_id, full.get("rules") or {}, now)
    return _result(
        DATE_ONLY, since, current, source="supabase", detail={"candidate_ids": ids, **why}
    )
