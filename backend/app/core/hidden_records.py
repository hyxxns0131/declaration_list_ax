"""화면·판단에서 빼는 실적접수번호(HS 결정 12/09). 담당: KHS

원본 수입신고서에 부품 재질이 없어 쓸 수 없는 실적이다. 드라이브에서 서류를 다시 불러와도
저장하지 않고, 이미 저장된 것도 목록에서 뺀다(로컬 DB 기록은 지우지 않음).
화주 id → 실적접수번호.
"""

HIDDEN_RECORDS: dict[str, frozenset[str]] = {
    "B": frozenset({"202200419648"}),  # 부품 재질 없음(원본 신고서·식약처 자료 모두 확인 안 됨)
}


def is_hidden(record_no: object, shipper_id: str | None = None) -> bool:
    """이 실적을 숨기는지. shipper_id가 없으면 어느 화주든 숨김 목록에 있으면 True."""
    no = str(record_no or "").strip()
    if not no:
        return False
    if shipper_id:
        return no in HIDDEN_RECORDS.get(shipper_id, frozenset())
    return any(no in s for s in HIDDEN_RECORDS.values())
