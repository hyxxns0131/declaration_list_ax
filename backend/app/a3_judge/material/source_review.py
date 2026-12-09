"""📎 자료 확인 — 재질 자료(수입신고서·라벨/현품사진)를 한눈에 + 서로 다른 점. 순수 함수. 담당: LSY [신규] (12/04 LSY 요청)

기존 도구 비고 '📎 자료 확인' 블록과 같은 모양. 값은 바꾸지 않고 보여 주기·경고만 한다(사진·라벨만으로 확정 안 함, AGENTS 7-9).
  📎 자료 확인 (기준일, 영문 제품명 'X' 자료 - 모델 코드 없는 행)
     수입신고서(접수번호): 재질
     현품사진: 부위=재질; 부위=재질
     ⚠️ 수입신고서·한글라벨 재질 다름: 한글라벨에만 A, B (신고서 '…' · 라벨 '…') → 확인 필요
     칸 재질에 없는 자료 재질: A, B → 이번 물품에 그 부위가 있는지 확인
같은 재질인지는 material/equiv.py(표기 차이·약어·코드명 세부)로 본다.
"""

import re
from datetime import date

from app.a3_judge.material.equiv import compare_sets, typo_of

TAG_SOURCE_REVIEW = "자료 확인"
PART_RE = re.compile(r"^\s*([^:=]+?)\s*[:=]\s*(.+)$")


def split_part(term: str) -> tuple[str, str]:
    """'내솥=금속제(불소수지도장)'·'패킹: 고무제' → (부위, 재질). 부위가 없으면 ('', 재질)."""
    m = PART_RE.match(term or "")
    return (m.group(1).strip(), m.group(2).strip()) if m else ("", (term or "").strip())


def _uniq(items: list[str]) -> list[str]:
    return list(dict.fromkeys(i for i in items if i))


def _not_in(terms: list[str], base: list[str], aliases, known) -> list[str]:
    """terms 중 base 어느 것과도 같은 재질이 아닌 것(모름은 빼지 않는다 → 보수적으로 표시)."""
    if not terms:
        return []
    if not base:
        return _uniq(terms)
    verdict = compare_sets(terms, base, aliases, known)
    return _uniq([t for t in terms if verdict.get(t) != "same"])


def review(
    today: date,
    model: str,
    name_en: str,
    decl: tuple[str, list[str]] | None,
    label_terms: list[str],
    cell_materials: list[str],
    aliases: dict[str, str] | None = None,
    known: set[str] | frozenset[str] | None = None,
) -> dict:
    """{lines: [...], warnings: [...], note: 비고 한 줄 | None}. 자료가 하나도 없으면 빈 결과."""
    decl_mats = list(decl[1]) if decl else []
    # 신고서 재질의 뚜렷한 오타는 공식 코드명으로 맞춰 비교한다(12/09 LSY: '불수지도장'·'가열조용' 때문에 같은 재질이
    # 라벨과 다르다고 나오던 것). 원래 글자는 줄에 함께 보인다
    fixed = {m: f for m in decl_mats if known and (f := typo_of(m, known))}
    decl_mats = [fixed.get(m, m) for m in decl_mats]
    parts = [split_part(t) for t in label_terms]
    label_mats = _uniq([m for _, m in parts])
    if not decl_mats and not label_mats:
        return {"lines": [], "warnings": [], "note": None}
    head = f"📎 자료 확인 ({today.isoformat()}"
    if not model and name_en:
        head += f", 영문 제품명 '{name_en}' 자료 - 모델 코드 없는 행"
    lines = [head + ")"]
    if decl:
        lines.append(f"수입신고서({decl[0]}): {', '.join(decl_mats) or '재질 없음'}")
        if fixed:
            lines.append("오타로 보고 맞춤: " + ", ".join(f"{a} → {b}" for a, b in fixed.items()))
    if parts:
        shown = "; ".join(f"{p}={m}" if p else m for p, m in parts)
        lines.append(f"현품사진·라벨: {shown}")
    warnings: list[str] = []
    label_only = _not_in(label_mats, decl_mats, aliases, known) if decl_mats else []
    if label_only:
        warnings.append(
            f"⚠️ 수입신고서·한글라벨 재질 다름: 한글라벨에만 {', '.join(label_only)} "
            f"(신고서 '{', '.join(decl_mats)}' · 라벨 '{', '.join(label_mats)}') → 확인 필요"
        )
    extra = _not_in(_uniq(decl_mats + label_mats), cell_materials, aliases, known)
    if extra and cell_materials:
        warnings.append(
            f"칸 재질에 없는 자료 재질: {', '.join(extra)} → 이번 물품에 그 부위가 있는지 확인"
        )
    note = " / ".join(w.removeprefix("⚠️ ") for w in warnings) or None
    # 라벨에서만 나온 차이인지(신고서 재질은 칸에 다 있음) — 판단 쪽에서 '참고'로 낮출 때 쓴다(12/08 LSY)
    label_side_only = (
        not _not_in(decl_mats, cell_materials, aliases, known) if cell_materials else False
    )
    return {
        "lines": lines + warnings,
        "warnings": warnings,
        "note": note,
        "label_side_only": bool(warnings) and label_side_only,
    }
