"""규칙 기간(rule_since) — 신고건 나누기용. 순수 함수. 담당: LSY [신규] (12/03 JUJ 요청: 이전 규칙 기간 신고건 보존)

확정 기준(JUJ 요청 12/03):
- 새 규칙은 설정 저장에 성공한 때부터 새 기간 행에 적용한다.
- 이전 기간 행의 값·판단·신고건 묶음·final_value는 그대로 둔다.
- 다른 기간의 행은 한 신고건으로 합치지 않는다.

행의 기간은 HistoryRow.rule_since(KHS 요청 중), 지금 기간은 JUJ engine.current_rules_since(아직 push 전)가 정한다.
둘 다 아직 없으므로 getattr로 읽고, 없으면 기간 구분 없이 예전처럼 동작한다(값이 생기면 저절로 켜진다).
JUJ 함수가 공유되면 row_since·current_since·in_current_period를 그쪽 공개 함수로 바꾼다(확인 필요).
"""

from app.core.schema.declaration import Declaration
from app.core.schema.history import HistoryRow


def row_since(row: HistoryRow) -> str:
    """행이 만들어진(또는 다시 읽힌) 규칙 기간. 없으면 ''."""
    return str(getattr(row, "rule_since", None) or "")


def current_since(shipper_id: str) -> str | None:
    """지금 규칙 기간. JUJ engine.current_rules_since가 있으면 그 값, 없으면 None(기간 구분 안 함).

    행 칸 HistoryRow.rule_since(KHS)가 아직 없으면 None — 행마다 기간을 모르는데 규칙만 바뀌었다고
    모든 행을 '이전 기간'으로 보면 새로 올린 행도 묶이지 않는다(12/04 dev 합칠 때 확인)."""
    if "rule_since" not in HistoryRow.model_fields:
        return None
    try:
        from app.a4_settings.engine import service as engine

        fn = getattr(engine, "current_rules_since", None)
        if fn is None:
            return None
        value = fn(shipper_id)
    except Exception:  # noqa: BLE001 — 기간을 모르면 예전처럼(전체 행을 지금 규칙으로)
        return None
    return str(value) if value else None


def in_current_period(row: HistoryRow, current: str | None) -> bool:
    """current가 없으면(규칙을 저장한 적 없음·기능 꺼짐) 모든 행이 지금 기간.
    current가 있으면 행 기간이 같을 때만. 기간 기록이 없는 행 = 규칙 저장 전에 만든 행 → 이전 기간."""
    if not current:
        return True
    return row_since(row) == current


def with_since(decl: Declaration, since: str) -> Declaration:
    """Declaration.rule_since(KHS 요청 중)에 기간을 적는다. 칸이 아직 없으면 그대로 돌려준다."""
    if "rule_since" not in type(decl).model_fields:
        return decl
    return decl.model_copy(update={"rule_since": since or None})
