"""한글 제품명에 모델명 붙이기(product_name_with_model). 순수 함수. 담당: KHS [신규] (로직 점검 반영 11/25)

켜면 '전기밥솥(RC-100)'처럼 모델 코드를 괄호로 붙이고, 끄면 붙어 있던 '(모델)'을 뗀다.
프로그램 값(ai_value)만 바꾸고 담당자가 고친 값(final_value)은 건드리지 않는다(AGENTS 0-5).
판단(이력·수입신고서에서 제품명 채우기)이 끝난 뒤에 부른다.
"""

import re

from app.core.schema.history import C_NAME_EN, C_NAME_KO, HistoryRow
from app.core.schema.shipper import ShipperSettings


def style_name(name: str, model: str, with_model: bool) -> str:
    """켜면 '(모델)'이 없을 때만 끝에 붙이고, 끄면 이름 안의 '(모델)'을 모두 뗀다."""
    name, model = name.strip(), model.strip()
    if not name or not model:
        return name
    # 부분품 행: '전기밥솥(CR-0675FW) 부분품'처럼 모델 괄호 뒤에 '부분품'(12/11 LSY, PM 임시 권한)
    if name.endswith(" 부분품") and name != "부분품":
        return f"{style_name(name[: -len(' 부분품')], model, with_model)} 부분품"
    tag = re.compile(r"\s*\(" + re.escape(model) + r"\)", re.I)
    if with_model:
        return name if tag.search(name) else f"{name}({model})"
    return re.sub(r"\s{2,}", " ", tag.sub("", name)).strip()


# 영문·숫자가 섞인 괄호 = 모델 코드 표기(예: '(CR-0675FGB)'). 'RICE COOKER(WHITE)' 같은 낱말 괄호는 아님
MODEL_TAG = re.compile(
    r"\s*\(\s*(?=[A-Z0-9-]*\d)(?=[A-Z0-9-]*[A-Z])[A-Z0-9][A-Z0-9-]{3,}\s*\)", re.I
)


def style_name_en(name: str, model: str, with_model: bool) -> str:
    """영문 제품명의 모델 괄호를 한글 제품명과 같게(12/11 SAMC 회의: W열 영문명 괄호 모델이 L열과 안 맞음).
    다른 모델 괄호는 모두 떼고, 켜면(product_name_with_model) 이 행 모델이 없을 때 끝에 하나 붙인다(완전히 같은 코드만 이 행 모델로 봄 —
    'CR-0675FGB'와 'CR-0675FGSMR'처럼 앞이 같아도 다른 모델)."""
    name, model = name.strip(), model.strip()
    if not name or not model:
        return name
    own = model.upper()
    kept = MODEL_TAG.sub(
        lambda m: m.group(0) if m.group(0).strip(" ()").upper() == own else "", name
    )
    kept = re.sub(r"\s{2,}", " ", kept).strip()
    if not with_model:  # 모델을 붙이지 않는 화주: 다른 모델만 떼고 이 행 모델 괄호는 있으면 그대로
        return kept
    return kept if f"({own})" in kept.upper().replace(" ", "") else f"{kept}({model})"


def apply_name_style(rows: list[HistoryRow], settings: ShipperSettings) -> None:
    with_model = bool(getattr(settings, "product_name_with_model", False))
    for r in rows:
        cell = r.cells.get(C_NAME_KO)
        if not cell or not isinstance(cell.ai_value, str) or not cell.ai_value:
            continue
        cell.ai_value = style_name(cell.ai_value, r.model, with_model)
    for r in rows:  # 영문 제품명 괄호 모델도 한글명과 같게(12/11, LSY · PM 임시 권한)
        cell = r.cells.get(C_NAME_EN)
        if not cell or not isinstance(cell.ai_value, str) or not cell.ai_value:
            continue
        cell.ai_value = style_name_en(cell.ai_value, r.model, with_model)
