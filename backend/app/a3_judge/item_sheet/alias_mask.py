"""드라이브 시트·검토용 엑셀로 나가는 글자의 화주명을 별칭(A사·B사·C사)으로 바꾼다. 담당: LSY [신규] (12/01 LSY 요청)

- 화주명 목록은 core/masking.load_names()(PC 안 mask_names.json, {화주 id: [이름]})를 읽기만 한다.
  그 화주 id의 이름 → '{별칭}사'(A사·B사, 새 화주는 탭 1 별칭 C사 등). 화주를 모르는 목록('*')의 이름 → [화주].
- 연락처(전화·팩스·이메일)·사업자번호는 core/masking.mask_screen_text로 [화주]. 'A기업' 표기는 'A사'로.
- 제조사·수출자 이름은 바꾸지 않는다(목록에 없음, 매니저 요청 11/30: 같은 제조사 판단용).
- 유니패스에 올리는 신고용 엑셀은 바꾸지 않는다(원래 값 그대로 신고해야 해서) — 화면·공유용 출력에만.
"""

import re

from app.core.masking import MASK, load_names, mask_screen_text


def _alias(shipper_id: str) -> str:
    if len(shipper_id) == 1:
        return f"{shipper_id}사"
    from app.a3_judge.model_docs.service import shipper_alias

    return f"{shipper_alias(shipper_id)}사"


def shipper_label(shipper_id: str) -> str:
    """결과물에 보이는 화주 가명(A사·B사, 새 화주 S0003 → 탭 1 별칭 'C사'). 내부 id와 구분해 쓴다(12/03)."""
    return _alias(shipper_id)


def alias_pairs() -> list[tuple[re.Pattern[str], str]]:
    out: list[tuple[str, str]] = []
    for sid, names in load_names().items():
        to = MASK if sid == "*" else _alias(sid)
        out += [(n, to) for n in names if n and not re.fullmatch(r"[A-Z]\s?(사|기업)", n)]
    out.sort(
        key=lambda p: len(p[0]), reverse=True
    )  # 긴 이름부터(짧은 이름이 긴 이름 일부를 먼저 바꾸지 않게)
    return [(re.compile(re.escape(n), re.IGNORECASE), to) for n, to in out]


def alias_text(text: str, pairs: list[tuple[re.Pattern[str], str]] | None = None) -> str:
    if not text:
        return text
    for rx, to in pairs if pairs is not None else alias_pairs():
        text = rx.sub(to, text)
    return mask_screen_text(text, [])


def alias_values(values: list[list[str]]) -> list[list[str]]:
    """시트 값 전체(2차원)를 한 번에 바꾼다."""
    pairs = alias_pairs()
    return [[alias_text(str(v), pairs) if isinstance(v, str) else v for v in row] for row in values]
