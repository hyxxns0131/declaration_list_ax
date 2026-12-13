"""신고건 안 행 순서·신고건 순서 = 화주 설정 sort_by. 순수 함수. 담당: LSY [신규] (로직 점검 반영 11/25)

sort_by는 정렬 기준 목록(앞이 우선). 비우면 서류(표) 순서 그대로.
- model: 모델 코드 순
- name_ko: 한글 제품명 순
- bl: B/L 번호 순
- material: 재질 순
같은 값이면 원래 순서를 지킨다(안정 정렬). 신고건은 정렬된 첫 행 순서대로 만들어지므로 신고건 순서도 따라 바뀐다.
"""

from collections.abc import Callable

from app.core.schema.history import C_BL, C_MATERIAL, C_NAME_EN, C_NAME_KO, C_RECORD, HistoryRow

SORT_KEYS: dict[str, Callable[[HistoryRow], str]] = {
    "model": lambda r: r.model.upper(),
    "name_ko": lambda r: r.text(C_NAME_KO),
    "bl": lambda r: r.text(C_BL).upper(),
    "material": lambda r: r.text(C_MATERIAL),
    "record": lambda r: (
        r.text(C_RECORD).split(" (")[0].strip()
    ),  # 실적번호만(승인일 괄호 뺌), 12/07
    "name_en": lambda r: r.text(C_NAME_EN).upper(),
}

# sort_by가 비었을 때 기본 행 순서(12/07 LSY): 화주 설정 '자료 폴더 검색 기준'(folder_search_basis, JUJ)을 따른다.
# 모델번호 화주 → 모델 순, 실적번호 화주 → 실적번호 → 영문 제품명 순. 설정도 없으면 표 순서.
DEFAULT_SORT_BY_BASIS: dict[str, list[str]] = {"model": ["model"], "record": ["record", "name_en"]}


def effective_sort_by(sort_by: list[str] | None, basis: object) -> list[str]:
    if sort_by:
        return list(sort_by)
    return list(DEFAULT_SORT_BY_BASIS.get(basis, [])) if isinstance(basis, str) else []


def sort_rows(rows: list[HistoryRow], sort_by: list[str] | None) -> list[HistoryRow]:
    keys = [SORT_KEYS[k] for k in (sort_by or []) if k in SORT_KEYS]
    out = (
        sorted(rows, key=lambda r: tuple((f(r) == "", f(r)) for f in keys)) if keys else list(rows)
    )  # 빈 값은 뒤로 (값이 있는 행이 먼저)
    return _children_after_parent(out)


def _children_after_parent(rows: list[HistoryRow]) -> list[HistoryRow]:
    """세트 나눔 짝 행(parent_row_id)은 원래 행 바로 아래에(12/10 LSY: 영문명 '- SPOON' 정렬로 떨어지던 것)."""
    ids = {r.row_id for r in rows}
    kids: dict[str, list[HistoryRow]] = {}
    for r in rows:
        if r.parent_row_id and r.parent_row_id in ids:
            kids.setdefault(r.parent_row_id, []).append(r)
    if not kids:
        return rows
    out: list[HistoryRow] = []
    for r in rows:
        if r.parent_row_id and r.parent_row_id in ids:
            continue
        out.append(r)
        out.extend(kids.get(r.row_id, []))
    return out
