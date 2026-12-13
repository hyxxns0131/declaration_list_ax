"""재질 판단: ① 이력 → ② 이전 수입신고서 → ③ 시험성적서 → ④ 현품사진·라벨. 담당: LSY [재사용] A3-1

- 순서는 화주 설정 material_source_order(기본 HISTORY·IMPORT_DECL·TEST_REPORT·PHOTO, RULES 11-4).
- 첫 근거로 값을 정하고, 다른 근거가 다른 재질을 말하면 후보로 함께 보여 주고 '확인 필요'(DESIGN 1장 7번).
- ④ 사진·라벨은 단독 확정 금지. 모두 없으면 "현품사진·한글표시 자료 추가 필요 ({모델})"(RULES 11-2).
"""

from pydantic import BaseModel
from pydantic import Field as PField

from app.a3_judge.material.codes import normalize
from app.a3_judge.material.sources.from_history import from_history
from app.a3_judge.material.sources.from_import_decl import from_import_decl
from app.a3_judge.material.sources.from_label_photo import from_label_photo
from app.a3_judge.material.sources.from_test_report import from_test_report
from app.core.schema.document import ParsedDocument
from app.core.schema.fields import Evidence, Flag
from app.core.schema.history import HistoryRow
from app.core.schema.record import Record

MISSING_TEXT = "현품사진·한글표시 자료 추가 필요 ({model})"
DEFAULT_ORDER = ["HISTORY", "IMPORT_DECL", "TEST_REPORT", "PHOTO"]


class MaterialResult(BaseModel):
    value: str | None
    evidence: list[Evidence] = PField(default_factory=list)
    flag: Flag = "ok"
    memo: str = ""
    candidates: list[str] = PField(default_factory=list)  # 다른 근거가 말한 재질(담당자가 고른다)
    typo_fixes: dict[str, str] = PField(
        default_factory=dict
    )  # 오타로 보고 맞춘 것 {원래: 공식 이름} (비고 끝에)


def resolve_material(
    model: str,
    past: HistoryRow | None,
    aliases: dict[str, str],
    product: dict | None = None,
    records: list[Record] | None = None,
    docs: list[ParsedDocument] | None = None,
    order: list[str] | None = None,
    known: set[str] | frozenset[str] | None = None,
) -> MaterialResult:
    found: list[tuple[str, Evidence]] = []
    photo: Evidence | None = None
    for src in order or DEFAULT_ORDER:
        if src == "HISTORY":
            hit = from_history(past)
        elif src == "IMPORT_DECL":
            hit = from_import_decl(product)
        elif src == "TEST_REPORT":
            hit = from_test_report(model, records or [])
            if hit:
                hit = (to_code_names(hit[0], aliases, known), hit[1])
        else:
            photo = from_label_photo(docs or [])
            hit = None
        if hit:
            found.append(hit)

    if not found:
        evs = [
            Evidence(
                source="RULE", ref="material_source_order", note="이력·신고서·성적서 근거 없음"
            )
        ]
        if photo:
            return MaterialResult(
                value=None,
                evidence=[photo, *evs],
                flag="need_check",
                memo="확인 필요: 라벨로 재질 선택",
            )
        return MaterialResult(
            value=MISSING_TEXT.format(model=model or "모델 미상"), evidence=evs, flag="need_input"
        )

    fixes: dict[str, str] = {}
    norm = [
        (normalize(raw, aliases, set(known) if known else None, fixes), ev) for raw, ev in found
    ]
    (value, uncertain), _ = norm[0]
    evidence = [ev for _, ev in norm]
    others = []
    conflict = False
    mine = _mat_set(value)
    for (v, _), ev in norm[1:]:
        if v != value and v not in others:
            others.append(v)
            # 시험성적서는 실적 단위(여러 모델을 함께 검사)라 제품 재질보다 많을 수 있다 →
            # 성적서 재질이 이 값을 모두 포함하면 다름으로 보지 않는다(12/07 LSY). 후보에는 남김.
            covered = (
                ev.source == "TEST_REPORT"
                and mine
                and _report_overlaps(mine, _mat_set(v), aliases, known)
            )
            conflict = conflict or not covered
    flag: Flag = "ok"
    memo = ""
    if uncertain:
        flag, memo = "need_check", "재질 코드명 확인 필요"
    if conflict:
        flag = "need_check"
        memo = (memo + " / " if memo else "") + "근거마다 재질이 다름: 후보에서 고르세요"
    if photo:
        evidence.append(photo)
    return MaterialResult(
        value=value,
        evidence=evidence,
        flag=flag,
        memo=memo,
        candidates=[value, *others],
        typo_fixes=fixes,
    )


def _mat_set(value: str | None) -> set[str]:
    """'고무제, 스테인레스' → {'고무제', '스테인레스'}(재질 비교용)."""
    return {m.strip() for m in str(value or "").split(",") if m.strip()}


def _report_overlaps(mine: set[str], report: set[str], aliases, known) -> bool:
    """시험성적서는 실적 단위·검체 표기라 이름이 거칠다('금속제'+'불소수지' ↔ '금속제(불소수지도장)').
    같은 재질(equiv.compare='same')이 하나라도 있으면 다름으로 보지 않는다(12/09 A사 노랑 과다).
    겹치는 재질이 전혀 없을 때만 '근거마다 다름'. 후보에는 그대로 남긴다."""
    from app.a3_judge.material.equiv import compare

    if mine <= report:
        return True
    names = set(known) if known else None
    return any(compare(r, m, aliases, names) == "same" for r in report for m in mine)


def to_code_names(text: str, aliases: dict[str, str], known) -> str:
    """성적서 검체 재질 → 식약처 재질 코드명(12/09 담당자: 최종은 코드명 기준).
    '금속제' + '불소수지' → '금속제(불소수지도장)'처럼, 공식 코드명과 같은 재질(equiv 'same')이면 그 이름으로 바꾸고,
    더 자세한 코드명에 이미 들어간 바탕 이름('금속제')은 뺀다. 코드명 목록이 없으면 그대로."""
    from app.a3_judge.material.codes import split_materials
    from app.a3_judge.material.equiv import compare, split_code_name

    names = sorted(set(known or ()))
    if not names:
        return text
    lower = {k.lower(): v for k, v in aliases.items()}
    raws = [lower.get(r.lower(), r) for r in split_materials(text)]
    out: list[str] = []
    used: set[str] = set()
    # 1) 바탕 이름('금속제')은 코드명이 아님 → 같이 적힌 재질 X로 '금속제(X…)' 코드명이 하나로 정해지면 합친다
    #    (12/09 확인: '금속제'는 코드명 없음, '불소수지'는 따로도 코드명 → 둘이 같이 있을 때만 '금속제(불소수지도장)')
    for base in raws:
        if base in names:
            continue
        for x in raws:
            if x == base or x in used:
                continue
            hits = [
                n
                for n in names
                if split_code_name(n)[0] == base and split_code_name(n)[1].startswith(x)
            ]
            if len(hits) == 1:
                out.append(hits[0])
                used |= {base, x}
                break
    for name in raws:
        if name in used:
            continue
        if name not in names:
            hits = [n for n in names if compare(name, n, aliases, set(names)) == "same"]
            if len(hits) == 1:  # 하나로 정해질 때만 바꾼다(여럿이면 그대로 두고 '코드명 확인 필요')
                name = hits[0]
        if name not in out:
            out.append(name)
    return ", ".join(sorted(out))
