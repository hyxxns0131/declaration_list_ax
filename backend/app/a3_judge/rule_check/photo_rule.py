"""현품 사진 안내 — 화주 설정(JUJ 기업 설정)을 읽어 비고에만 표시. 값은 바꾸지 않는다. 담당: LSY (12/03)

읽는 설정(get_rules, a4_settings — 읽기만):
- photo_submission_mode: 'reuse'(같은 모델의 기존 사진 재사용) | 'per_declaration'(신고건마다 새 사진)
  per_declaration인데 이번 선적 서류에 현품사진·라벨이 없으면 → "현품 사진 추가 필요".
  reuse면 이번 서류에 없어도 안내하지 않는다(모델 자료 폴더의 기존 사진을 쓴다, model_docs).
- photo_color_required + photo_color_products(한 줄에 하나, 제품명 또는 모델):
  대상 제품이면 → 사진이 없으면 "색상 확인 사진 추가 필요", 있으면 "사진에서 색상이 보이는지 검토 필요".
  대상 맞추기(제안, JUJ와 합의 필요): 띄어쓰기·기호·대소문자를 빼고, 적은 값이 모델 코드·한글/영문 제품명 안에 있으면 대상.
  너무 짧은 값(2자 이하)은 엉뚱한 제품에 걸리므로 쓰지 않는다. 목록이 비어 있으면 행에는 안내하지 않는다
  (설정 화면이 '대상 제품 확인 필요'를 보여 줌, 모든 제품에 적용한다는 뜻 아님).
- 사진만으로 재질·실적을 정하지 않는다(AGENTS 7-9). 시험성적서 색 비교(color_check)와는 별개.
"""

import re

PHOTO_TYPES = {"PHOTO", "LABEL"}
MIN_TARGET_LEN = 3


def _norm(text: str) -> str:
    return re.sub(r"[^0-9A-Z가-힣]", "", (text or "").upper())


def color_targets(products_text: str) -> list[str]:
    out: list[str] = []
    for line in re.split(r"[\n,;]+", products_text or ""):
        t = _norm(line)
        if len(t) >= MIN_TARGET_LEN and t not in out:
            out.append(t)
    return out


def is_color_target(targets: list[str], model: str, name_ko: str, name_en: str) -> str:
    """맞은 대상 값(원래 적은 값은 모름 → 정리한 값)을 돌려준다. 없으면 ''."""
    hay = [_norm(model), _norm(name_ko), _norm(name_en)]
    for t in targets:
        if any(t and t in h for h in hay):
            return t
    return ""


def check_photo(
    *,
    mode: str,
    has_photo: bool,
    color_required: bool,
    color_products: str,
    model: str,
    name_ko: str,
    name_en: str,
) -> dict[str, str | None]:
    """{'사진': 안내 또는 None, '색상 사진': 안내 또는 None}"""
    photo = None
    if mode == "per_declaration" and not has_photo:
        photo = "현품 사진 추가 필요(이 화주는 신고건마다 현품 사진을 받음) → 탭 3 서류 올리기"
    color = None
    if color_required:
        hit = is_color_target(color_targets(color_products), model, name_ko, name_en)
        if hit:
            if has_photo:
                color = "색상 확인 대상 제품 → 현품 사진에서 색상이 보이는지 검토 필요"
            elif mode == "reuse":
                color = "색상 확인 대상 제품 → 기존 사진(모델 자료)에서 색상이 보이는지 검토 필요"
            else:
                color = "색상 확인 사진 추가 필요(색상 확인 대상 제품) → 탭 3 서류 올리기"
    return {"사진": photo, "색상 사진": color}
