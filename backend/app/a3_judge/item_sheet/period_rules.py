"""품목사항 검사·생성에 쓸 '당시 규칙' 고르기. 담당: LSY [신규] (12/04 JUJ 연결 요청)

신고건(또는 고른 행)의 규칙 기간 rule_since로 JUJ engine.rules_at을 부른다(AGENTS 5-6).
- r.ok면 그 규칙(지금 기간 = 지금 규칙, 과거 기간 = 당시 규칙)으로 검사·생성한다.
- 못 찾으면 지금 규칙으로 대신 만들지 않고 보류한다 → 이유 = r.message("당시 규칙 확인 필요: …").
- 한 신고건 안에 규칙 기간이 다른 행이 섞이면 보류(어느 규칙인지 정할 수 없음).
- Supabase에서 찾아야 하는 과거 기간은 로그인 토큰(user_token)이 있어야 읽힌다 → 라우터가 요청 세션 토큰을 넘긴다.
"""

from collections.abc import Sequence

from app.a4_settings.engine.service import rules_at
from app.core.schema.declaration import Declaration
from app.core.schema.history import HistoryRow
from app.core.schema.shipper import ShipperSettings

R_MIXED = "규칙 기간이 다른 행이 섞여 있음 — 같은 규칙 기간 행끼리만 한 신고건으로 만들 수 있습니다"


def rows_since(rows: Sequence[HistoryRow]) -> tuple[str | None, bool]:
    """(행들의 규칙 기간, 섞였는지). 기간 기록이 없는 행은 첫 기간(None)."""
    found = {getattr(r, "rule_since", None) or None for r in rows}
    if len(found) > 1:
        return None, True
    return (next(iter(found)) if found else None), False


class PeriodRules:
    """같은 요청 안에서 기간별 rules_at 결과를 한 번만 묻는다(신고건이 많아도 Supabase 조회 1번)."""

    def __init__(self, shipper_id: str, user_token: str | None = None) -> None:
        self.shipper_id = shipper_id
        self.user_token = user_token
        self._cache: dict[str | None, tuple[ShipperSettings | None, str]] = {}

    def at(self, since: str | None) -> tuple[ShipperSettings | None, str]:
        """(규칙, 보류 이유). 규칙이 있으면 이유는 ''."""
        if since not in self._cache:
            r = rules_at(self.shipper_id, since, user_token=self.user_token)
            self._cache[since] = (r.rules, "") if r.ok and r.rules else (None, r.message)
        return self._cache[since]

    def for_rows(
        self, rows: Sequence[HistoryRow], decl: Declaration | None = None
    ) -> tuple[ShipperSettings | None, str]:
        """행(·신고건)에 맞는 규칙. 신고건에 기간이 적혀 있으면 그것, 없으면 행의 기간."""
        since, mixed = rows_since(rows)
        if mixed:
            return None, R_MIXED
        decl_since = getattr(decl, "rule_since", None) if decl else None
        if decl_since and since and decl_since != since:
            return None, R_MIXED
        return self.at(decl_since or since)
