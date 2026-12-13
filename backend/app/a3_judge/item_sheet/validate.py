"""고른 행이 한 신고건인지 검사. 아니면 이유를 B/L·모델로. 순수 함수. 담당: LSY [재사용] A3-5

기존 item_sheet.check_one_declaration과 같은 역할.
"""

from app.a3_judge.grouping.keys import key_tuple, material_key, row_key
from app.a3_judge.item_sheet.build import WHERE
from app.core.schema.history import C_BL, HistoryRow
from app.core.schema.shipper import ShipperSettings

KEY_LABELS = ("모선", "제조사", "재질", "색상")
# 담당자가 직접 한 신고건으로 합친 행(같은 group_override, 12/08 기업 피드백: 실적번호가 달라도 한 건으로 묶는 경우)은
# 재질·색상이 달라도 막지 않는다. 모선·제조사는 신고건의 반드시 조건이라 계속 막는다(AGENTS 4-5 grouping/split).
HARD_KEYS = 2


def check_one_declaration(rows: list[HistoryRow], settings: ShipperSettings) -> list[str]:
    """빈 목록이면 한 신고건. 아니면 사람이 읽을 이유 목록."""
    if not rows:
        return ["고른 행이 없습니다."]
    reasons: list[str] = []
    # 여러 화주를 한 표에서 볼 때(12/03 JUJ 안내): 화주가 다른 행은 한 신고건이 될 수 없다
    shippers = sorted({r.shipper_id for r in rows})
    if len(shippers) > 1:
        reasons.append(
            f"화주가 다른 행이 섞여 있습니다({', '.join(shippers)}사) → 화주별로 나눠 고르세요"
        )
    first = key_tuple(row_key(rows[0], settings))
    manual = rows[0].group_override
    checked = HARD_KEYS if manual and all(r.group_override == manual for r in rows) else 4
    for r in rows[1:]:
        k = key_tuple(row_key(r, settings))
        diff = [KEY_LABELS[i] for i in range(checked) if k[i] != first[i]]
        if diff:
            reasons.append(
                f"{r.text(C_BL)} {r.model}: 첫 행({rows[0].text(C_BL)} {rows[0].model})과 "
                f"{'·'.join(diff)}이(가) 다릅니다"
            )
    no_mat = [f"{r.text(C_BL)} {r.model}".strip() for r in rows if not material_key(r)]
    if no_mat:
        # 재질이 정해지지 않은 행은 신고할 수 없다(신고 묶음에서도 따로 둔다, 11/26 LSY)
        reasons.append(f"재질이 정해지지 않은 행: {', '.join(no_mat)} → {WHERE['material']}")
    max_rows = settings.max_rows_per_declaration
    if max_rows and len(rows) > max_rows:
        reasons.append(f"신고당 최대 {max_rows}행입니다 (고른 행 {len(rows)}개)")
    return reasons
