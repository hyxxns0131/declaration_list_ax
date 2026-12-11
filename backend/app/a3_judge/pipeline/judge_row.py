"""한 행 판단: 이력 조회 → 제품명 → 재질 → 재질 구분 → 제조사 → 실적. 담당: LSY [재사용] A3-1·A3-2·A3-3

- final_value가 있는 칸은 프로그램 값만 바꾸고 화면 값은 그대로(HistoryRow.set_ai).
- 승인된 행은 건너뛴다.
- 판단마다 evidence를 남긴다. 근거가 없으면 비우고 '확인 필요'(AGENTS 0-5).
- judge_row_detail은 화면 팝오버(DESIGN 5장 JudgeEvidence)용 후보·근거도 돌려준다.
"""

import re

from app.a2_registry.records.service import (
    expires_on,
    is_expired,
    parse_record_cell,
    record_status,
    to_date,
)
from app.a3_judge.factory.choose import choose_factory
from app.a3_judge.history_lookup.lookup import find_past
from app.a3_judge.history_lookup.model_key import join_maker, norm_company, split_maker
from app.a3_judge.material.codes import material_list
from app.a3_judge.material.label_diff import TAG_LABEL, label_terms_from, label_warning
from app.a3_judge.material.resolve import DEFAULT_ORDER, resolve_material
from app.a3_judge.material.source_review import TAG_SOURCE_REVIEW
from app.a3_judge.material.source_review import review as source_review
from app.a3_judge.material.unmodeled import TAG_UNMODELED, find_by_name, name_key
from app.a3_judge.pipeline.context import JudgeContext
from app.a3_judge.pipeline.evidence import ev
from app.a3_judge.record_pick import no_record
from app.a3_judge.record_pick.eligibility import covers_materials
from app.a3_judge.record_pick.multi_record import choose_split
from app.a3_judge.record_pick.rank import choose_record, expiry_warning
from app.a3_judge.rule_check.maker_rule import check_maker
from app.a3_judge.rule_check.material_rule import check_material
from app.a3_judge.rule_check.photo_rule import PHOTO_TYPES, check_photo
from app.a3_judge.rule_check.record_rule import check_record
from app.a3_judge.spare_parts.model_change import TAG_MODEL_CHANGE, apply_model_change
from app.a3_judge.spec_class.classify import judge_spec
from app.a3_judge.spec_class.parse import canonical, parse_spec
from app.a3_judge.spec_class.tables import RULE_KEY as RULE_KEY_SPEC
from app.a4_settings.engine import service as engine
from app.core.schema.fields import Evidence, Field
from app.core.schema.history import (
    C_BL,
    C_MAKER,
    C_MATERIAL,
    C_NAME_EN,
    C_NAME_KO,
    C_NOTE,
    C_PRICE,
    C_RECORD,
    C_SPEC,
    COLOR_COLUMN,
    OUTER_COLOR_COLUMN,
    HistoryRow,
)

TAG_RECORD = "실적"
TAG_MAKER = "제조사"
TAG_SPEC = "재질 구분"
TAG_MATERIAL_RULE = "재질 규칙"
TAG_SPEC_TEXT_NUMBER = "성적서 깊이"  # 예전 비고 태그(지금은 실적 근거 '참고'로만, 12/09 LSY)
TAG_MATERIAL_TYPO = "재질 오타"  # 예전 비고 태그(지금은 재질 근거 '참고'로만, 12/09 LSY)
TAG_RECORD_RULE = "실적 규칙"
TAG_PHOTO = "현품 사진"
TAG_COLOR_PHOTO = "색상 사진"
TAG_MAKER_RULE = "제조사 규칙"
TAG_NO_SOURCE = "등록 자료"
# 탭 2에 이 제품 신고서·실적이 하나도 없고 과거 이력도 없을 때(12/04 LSY: 왜 비었는지 보이게)
NO_SOURCE_NOTE = (
    "탭 2에 이 제품 수입신고서·실적이 없음(과거 이력도 없음) → 드라이브에 수입신고서·시험성적서를 올리고 "
    "탭 2에서 가져오기, 처음 들어오는 제품이면 정밀검사 대상"
)


def _is_doc_missing_mark(row: HistoryRow, col: str) -> bool:
    cell = row.cells.get(col)
    return bool(cell and cell.flag == "need_input" and cell.final_value is None)


def _real_name(ko: str, model: str) -> bool:
    """한글 제품명이 실제 이름인지. 모델 코드만 들어 있거나(B사 숫자 품목코드, 12/04) 비면 아님."""
    t = (ko or "").strip()
    if not t or t.upper() == (model or "").upper():
        return False
    return not re.fullmatch(r"[\d\s()-]+", t)


MODEL_TAG_RE = re.compile(
    r"\s*\(\s*(?=[A-Z0-9-]*\d)(?=[A-Z0-9-]*[A-Z])[A-Z0-9][A-Z0-9-]{3,}\s*\)", re.I
)


def strip_model_tags(ko: str) -> str:
    """가져온 한글 제품명에서 '(모델 코드)'를 뗀다(12/04: 다른 모델 이력·신고서 이름을 쓰면 그 모델 코드가 남아
    '에어프라이어(다른모델)(이모델)'처럼 됨). 모델은 화주 설정(product_name_with_model)이 이 행 모델로 다시 붙인다.
    '내솥(불소수지코팅)'처럼 한글 괄호는 그대로."""
    return MODEL_TAG_RE.sub("", ko or "").strip()


def other_model_tags_off(text: str, model: str) -> str:
    """영문명: 이 행 모델이 아닌 '(모델 코드)'만 뗀다(영문명은 모델을 다시 붙이는 설정이 없어 이 행 모델은 둠)."""
    own = (model or "").strip().upper()
    return MODEL_TAG_RE.sub(
        lambda m: m.group(0) if m.group(0).strip(" ()").upper() == own else "", text or ""
    ).strip()


ITEM_NAME_NOTE = "선적서류 수입신고서 품목코드 줄의 한글 품명(글자 읽기 값일 수 있음) — 확인 필요"


PART_KO = "부분품"
PART_EN = "SPARE PARTS"


def _mark_part_names(row: HistoryRow) -> None:
    """부분품 행이면 한글·영문 제품명에 '부분품'·'SPARE PARTS'가 보이게(12/11 SAMC 회의 LSY):
    본품과 같은 모델로 나뉜 행이 왜 따로인지 이름만 보고 알게. 프로그램 값만, 이미 들어 있으면 그대로.
    담당자 확정 값(final_value)은 건드리지 않는다."""
    # 확실한 부분품만(12/11 LSY): CI 부분품 줄(부분품 시트·SPARE/부품 글자)을 본품 모델로 합친 행 = part_lines 있음.
    # 'parts' 같은 낱말 하나로만 부분품이 된 행은 이름을 바꾸지 않는다
    if not (row.is_part and row.part_lines):
        return
    for col, mark, fmt in (
        (C_NAME_KO, PART_KO, "{v} " + PART_KO),
        (C_NAME_EN, PART_EN, PART_EN + " FOR {v}"),
    ):
        cell = row.cells.get(col)
        if cell is None or cell.final_value is not None:
            continue
        v = str(cell.ai_value or "").strip()
        if not v or mark in v.upper() or mark in v or "SPARE PART" in v.upper():
            continue
        cell.ai_value = fmt.format(v=v)


SAME_KO_EN_NOTE = "확인 필요: 같은 한글 제품명 이력의 영문명"


def _en_from_same_ko(row: HistoryRow, history: list[HistoryRow]) -> None:
    """영문 제품명이 비었으면 한글 제품명(모델 괄호 뗀 것)이 같은 지난 이력의 영문명을 후보로(12/11 SAMC 회의: W열 영문명).
    가장 최근 행 1개, 모델 괄호는 떼고 쓴다(괄호는 이름 꾸미기에서 이 행 모델로). 확정 값은 그대로."""
    cell = row.cells.get(C_NAME_EN)
    if cell is not None and cell.final_value is not None:
        return
    if _real_name(row.text(C_NAME_EN), row.model):
        return
    ko = strip_model_tags(row.text(C_NAME_KO)).strip()
    if not ko:
        return
    for h in reversed(history):
        if h.row_id == row.row_id or not h.text(C_NAME_EN):
            continue
        if strip_model_tags(h.text(C_NAME_KO)).strip() != ko:
            continue
        en = strip_model_tags(h.text(C_NAME_EN)).strip()
        if not en:
            continue
        e = ev("HISTORY", h.row_id, f"이력 {h.text(C_BL)} 같은 한글명 '{ko}'")
        row.set_ai(C_NAME_EN, en, [e], flag="need_check", memo=SAME_KO_EN_NOTE)
        return


PART_GUESS = "부분품 추정 · 확인 필요"


def _part_guess_note(row: HistoryRow, history: list[HistoryRow]) -> None:
    """같은 B/L에 같은 모델의 금액 있는 행이 있는데 이 행만 금액 0이면 비고에 '부분품 추정 · 확인 필요'(12/11 LSY B안).
    이름·flag는 바꾸지 않고 ⚠️ 없이 비고 한 줄만(무상 부품인지 교체용 본품인지 서류로 알 수 없음)."""
    note = row.cells.setdefault(C_NOTE, Field())
    lines = [ln for ln in str(note.ai_value or "").splitlines() if ln.strip()]
    lines = [ln for ln in lines if not ln.startswith(PART_GUESS)]
    price = row.val(C_PRICE)
    guess = (
        not (row.is_part and row.part_lines)
        and bool(row.model)
        and isinstance(price, int | float)
        and price == 0
        and any(
            h.row_id != row.row_id
            and h.model.strip().upper() == row.model.strip().upper()
            and h.text(C_BL) == row.text(C_BL)
            and isinstance(h.val(C_PRICE), int | float)
            and h.val(C_PRICE) > 0
            for h in history
        )
    )
    if guess:
        lines.append(f"{PART_GUESS}: 같은 B/L·같은 모델 중 이 줄만 금액 0")
    note.ai_value = "\n".join(lines) or None


def _names(
    row: HistoryRow,
    past: HistoryRow | None,
    from_main: bool,
    product: dict | None,
    item: dict | None = None,
) -> None:
    if _is_doc_missing_mark(row, C_NAME_KO):
        return
    # 이력 이름이 모델 코드뿐이면(B사 숫자 품목코드) 수입신고서 한글명을 먼저 쓴다(12/04)
    if past and _real_name(past.text(C_NAME_KO), past.model):
        e = ev("HISTORY", past.row_id, f"이력 {past.text(C_BL)} 같은 모델 제품명")
        ko = strip_model_tags(past.text(C_NAME_KO))
        row.set_ai(C_NAME_KO, f"{ko} 부분품" if from_main and ko else ko or None, [e])
        if past.text(C_NAME_EN):
            en = other_model_tags_off(past.text(C_NAME_EN), row.model)
            row.set_ai(C_NAME_EN, f"SPARE PARTS FOR {en}" if from_main else en, [e])
        return
    if product and product.get("product_ko"):
        extra = f" · {product['_match_note']}" if product.get("_match_note") else ""
        e = ev("IMPORT_DECL", product.get("receipt_no", ""), "이전 수입신고서 한글명" + extra)
        # 합친 부분품 행은 본품 모델 신고서를 쓰므로 '부분품'을 붙인다
        merged_part = row.is_part and bool(row.part_lines)
        ko = strip_model_tags(product["product_ko"])
        row.set_ai(C_NAME_KO, f"{ko} 부분품" if merged_part else ko, [e])
        en = str(product.get("product_en") or product.get("model") or "")
        # 영문명도 탭 2 신고서 이름으로(12/04 사용자 요청: 서류 영문명과 달라도 신고서 이름을 씀). 서류 이름은 근거 메모에
        doc_en = row.text(C_NAME_EN)
        if en and doc_en.strip().upper() != en.strip().upper():
            note = (
                "이전 수입신고서 영문명"
                + extra
                + (f" (서류: {doc_en})" if _real_name(doc_en, row.model) else "")
            )
            row.set_ai(C_NAME_EN, en, [ev("IMPORT_DECL", product.get("receipt_no", ""), note)])
        return
    # B사(12/04): 탭 2 신고서와 못 이어도 선적서류 수입신고서 품목코드 줄에 한글 품명이 있으면 그것
    ko_item = strip_model_tags(str((item or {}).get("name_ko") or ""))
    if ko_item and not _real_name(row.text(C_NAME_KO), row.model):
        row.set_ai(
            C_NAME_KO,
            ko_item,
            [ev("IMPORT_DECL", row.model, ITEM_NAME_NOTE)],
            flag="need_check",
            memo=ITEM_NAME_NOTE,
        )
        return
    if not _real_name(row.text(C_NAME_KO), row.model):
        row.set_ai(
            C_NAME_KO, None, flag="need_check", memo="이력·수입신고서 없음: 한글 제품명 입력 필요"
        )


def _doc_maker(row: HistoryRow, ctx: JudgeContext) -> tuple[str, str, str]:
    """(회사명, 주소, 서류 doc_id) — C/O 생산자 우선(RULES 11-7)."""
    got = _doc_maker_typed(row, ctx)
    return got[0], got[1], got[2]


def _doc_maker_typed(row: HistoryRow, ctx: JudgeContext) -> tuple[str, str, str, str]:
    """(회사명, 주소, doc_id, 서류 종류)."""
    docs = ctx.docs_for(row)
    for t in ("CO", "CI", "PL", "BL"):
        for d in docs:
            if d.doc_type == t and d.manufacturer_name:
                return d.manufacturer_name, d.manufacturer_address, d.doc_id, t
    return "", "", "", ""


EXPORTER_NOTE = "확인 필요: C/O 없음 — 선적서류 회사명은 수출자일 수 있음, 실제 제조사 확인"


COMPANY_FORM_RE = re.compile(
    r"\b(CO|COMPANY|CORP|CORPORATION|LTD|LIMITED|INC|LLC|GMBH|PLC|PTE|PVT|SDN|BHD|"
    r"MANUFACTURING|MANUFACTORY|MFG|INDUSTRIAL|INDUSTRY|TRADING|FACTORY|THE)\b"
)


def company_core(name: str) -> str:
    """회사명 비교 키: 'ABC Ceramics Co., Ltd.' → 'ABCCERAMICS'. 회사 형태 글자·기호를 뺀다."""
    n = re.sub(r"\(.*?\)", " ", (name or "").upper())
    n = COMPANY_FORM_RE.sub(" ", re.sub(r"[.,&/]", " ", n))
    return re.sub(r"[^0-9A-Z가-힣]", "", n)


def _known_candidate(cands: list[dict], ctx: JudgeContext, shipper_id: str = "") -> str:
    """후보 공장 코드 중 탭 2(실적·수입신고서)에 나온 코드가 딱 하나면 그 코드."""
    from app.a2_registry.drive_import.shipping_decl import decl_factories

    # 탭 2 실적·수입신고서 + 선적서류 수입신고서(PDF)의 업소코드(12/04 LSY: 주소 표기가 달라 점수로는
    # 떨어져도 코드가 같으면 같은 공장)
    known = (
        {r.factory_code for r in ctx.records}
        | {str(p.get("maker_code") or "") for p in ctx.products.values()}
        | {str(v.get("factory_code") or "") for v in ctx.item_codes.values()}
        | {
            c
            for c, v in decl_factories().items()
            if not shipper_id or v.get("shipper") in (None, "", shipper_id)
        }
    )
    hits = {str(c.get("code") or "") for c in cands} & (known - {""})
    return next(iter(hits)) if len(hits) == 1 else ""


def _code_by_name(doc_name: str, ctx: JudgeContext) -> tuple[str, str] | None:
    """탭 2(실적·수입신고서)에 등록된 업소명 중 회사 형태를 뺀 이름이 같은 업소코드. 코드가 1개일 때만."""
    key = company_core(doc_name)
    if len(key) < 4:
        return None
    pairs = [(r.factory_name, r.factory_code) for r in ctx.records]
    pairs += [(p.get("maker_name", ""), p.get("maker_code", "")) for p in ctx.products.values()]
    hits = {code: name for name, code in pairs if code and name and company_core(name) == key}
    return next(((n, c) for c, n in hits.items()), None) if len(hits) == 1 else None


def _maker(
    row: HistoryRow, past: HistoryRow | None, ctx: JudgeContext, product: dict | None
) -> dict:
    """제조사 칸 + (12/04 회의 피드백) C/O가 아닌 선적서류(CI·PL·B/L) 회사명으로 채웠으면 '확인 필요'.
    담당자 확정 값·수입신고서(탭 2) 근거가 있으면 건드리지 않는다."""
    detail = _maker_inner(row, past, ctx, product)
    cell = row.cells.get(C_MAKER)
    if not cell or cell.final_value or cell.value in (None, ""):
        return detail
    srcs = {e.source for e in cell.evidence}
    if srcs & {"CI", "PL", "BL"} and not srcs & {"CO", "IMPORT_DECL", "HISTORY", "MANUAL"}:
        cell.flag = "need_check"
        if EXPORTER_NOTE not in cell.memo:
            cell.memo = " / ".join(x for x in (EXPORTER_NOTE, cell.memo) if x)
    return detail


def _maker_inner(
    row: HistoryRow, past: HistoryRow | None, ctx: JudgeContext, product: dict | None
) -> dict:
    """제조사 칸. 돌려주는 값: 팝오버용 {"candidates": [...], "notes": [...], "address": str}"""
    detail: dict = {"candidates": [], "notes": [], "address": ""}
    cell = row.cells.get(C_MAKER)
    if cell and cell.final_value:
        detail["notes"].append("담당자가 정한 값")
        detail["address"] = _doc_maker(row, ctx)[1]
        # 담당자가 고른 코드가 규칙에 맞는지 — 값은 그대로, 비고에만(RULES 11-7·11-9)
        name, code = split_maker(row.text(C_MAKER))
        facs, _src = ctx.factory_lookup(name) if code else (None, "")
        past_codes = {
            c
            for c in (
                split_maker(past.text(C_MAKER))[1] if past else "",
                (product or {}).get("maker_code", ""),
            )
            if c
        }
        problems = check_maker(
            code,
            facs,
            detail["address"],
            past_codes,
            bool(ctx.rule("prefer_past_factory_code", False)),
            ctx.addr_min_score,
        )
        row.set_note(TAG_MAKER_RULE, " / ".join(problems) or None)
        return detail
    row.set_note(TAG_MAKER_RULE, None)  # 사람 값이 없으면 규칙 경고도 없음
    doc_name, doc_addr, doc_id = _doc_maker(row, ctx)
    # 실적 고르기의 공장 비교는 업소코드·주소로(12/04 LSY: B사 PDF 공장명이 가명으로 바뀌어 이름으론 안 맞음).
    # 주소는 짝 맞은 탭 2 신고서 → 선적서류 수입신고서(품목코드 표) → 선적서류(C/O 등) 순서
    code_info = ctx.item_codes.get(re.sub(r"\s", "", row.model or ""), {})
    detail["address"] = (
        str((product or {}).get("maker_address") or "")
        or str(code_info.get("factory_address") or "")
        or doc_addr
    )
    if product and product.get("maker_code"):
        # 제품명이 같은 수입신고서(탭 2)가 있으면 그 제조사가 먼저(LSY 결정 12/04): 선적서류(B/L·CI 등)의
        # 회사는 제조사일 수도 수출자일 수도 있고, 수출자와 제조사가 다른 경우가 있다.
        detail["notes"].append("같은 제품 수입신고서(탭 2)의 해외제조업소 사용")
        row.set_ai(
            C_MAKER,
            join_maker(product.get("maker_name") or doc_name, product["maker_code"]),
            [ev("IMPORT_DECL", product.get("receipt_no", ""), "같은 제품 수입신고서 해외제조업소")],
        )
        row.set_note(TAG_MAKER, None)
        return detail
    if code_info.get("factory_code"):
        # B사(12/04): 선적서류 수입신고서 PDF에만 있는 공장 — 그 신고서에 공장이 하나일 때 붙은 업소코드
        from app.a2_registry.drive_import.shipping_decl import decl_factories

        fcode = str(code_info["factory_code"])
        fname = str(decl_factories().get(fcode, {}).get("name") or doc_name or "")
        note = "선적서류 수입신고서(PDF)의 해외제조업소 — 글자 읽기 값일 수 있음, 확인 필요"
        detail["notes"].append(note)
        row.set_ai(
            C_MAKER,
            join_maker(fname, fcode),
            [ev("IMPORT_DECL", fcode, note)],
            flag="need_check",
            memo=note,
        )
        row.set_note(TAG_MAKER, None)
        return detail
    past_val = past.text(C_MAKER) if past else ""
    past_name, past_code = split_maker(past_val)
    past_codes = {c for c in (past_code, (product or {}).get("maker_code", "")) if c}
    prefer_past = bool(ctx.rule("prefer_past_factory_code", False))

    if not doc_name:
        # C/O 없음 → 이전 신고 제조사(확인 필요)
        if past_val or (product and product.get("maker_name")):
            src_val = past_val or join_maker(product["maker_name"], product.get("maker_code", ""))  # type: ignore[index]
            src = (
                ev("HISTORY", past.row_id, "이전 신고 제조사")
                if past
                else ev(
                    "IMPORT_DECL",
                    (product or {}).get("receipt_no", ""),
                    "이전 수입신고서 해외제조업소",
                )
            )
            row.set_ai(
                C_MAKER,
                src_val,
                [src],
                flag="need_check",
                memo="확인 필요: C/O 없음, 이전 신고 제조사 사용",
            )
        else:
            row.set_ai(C_MAKER, None, flag="need_input", memo="C/O 자료 추가 필요")
        row.set_note(TAG_MAKER, None)
        return detail

    doc_type = _doc_maker_typed(row, ctx)[3] or "CO"
    co_ev = Evidence(
        source=doc_type,  # type: ignore[arg-type]
        ref=doc_id,
        note=f"C/O 생산자 {doc_name}"
        if doc_type == "CO"
        else f"{doc_type} 회사명 {doc_name}(수출자일 수 있음)",
    )
    facs, src = ctx.factory_lookup(doc_name)
    if facs is None:
        # 식약처 조회 실패 → 같은 회사의 이전 신고 코드, 없으면 회사명만
        if past_code and norm_company(past_name) == norm_company(doc_name):
            row.set_ai(
                C_MAKER,
                join_maker(doc_name, past_code),
                [co_ev, ev("HISTORY", past.row_id, "같은 회사 이전 신고 공장 코드")],  # type: ignore[union-attr]
                flag="need_check",
                memo="해외제조업소 조회 실패 → 이전 신고 코드 사용, 확인 필요",
            )
        elif product and product.get("maker_code"):
            # 조회 실패여도 짝이 맞은 수입신고서(탭 2)에 업소 코드가 있으면 그것(12/04)
            row.set_ai(
                C_MAKER,
                join_maker(product.get("maker_name") or doc_name, product["maker_code"]),
                [
                    co_ev,
                    ev(
                        "IMPORT_DECL",
                        product.get("receipt_no", ""),
                        "같은 제품 수입신고서 해외제조업소",
                    ),
                ],
                flag="need_check",
                memo="해외제조업소 조회 실패 → 수입신고서 업소코드 사용, 확인 필요",
            )
        elif hit := _code_by_name(doc_name, ctx):
            # 탭 2에 등록된 같은 회사(CO., LTD 등 뺀 이름)의 업소코드가 1개뿐이면 그것(12/04 LSY)
            reg_name, reg_code = hit
            row.set_ai(
                C_MAKER,
                join_maker(reg_name or doc_name, reg_code),
                [co_ev, ev("RULE", reg_code, f"탭 2 등록 업소명이 같음: {reg_name}")],
                flag="need_check",
                memo="해외제조업소 조회 실패 → 탭 2에 같은 이름으로 등록된 업소코드 사용, 확인 필요",
            )
        else:
            row.set_ai(
                C_MAKER,
                doc_name,
                [co_ev],
                flag="need_check",
                memo="해외제조업소 조회 실패 → 업소코드 수기 확인",
            )
        detail["notes"].append("식약처 해외제조업소 조회 실패")
        return detail

    if not doc_addr:
        # 서류(C/O 등)에 주소가 없으면 다른 자료의 주소로 같은 이름 공장을 고른다(12/04 LSY):
        # 짝 맞은 탭 2 신고서 → 선적서류 수입신고서 품목코드 줄 → 선적서류 수입신고서 공장 목록(이름 같음)
        doc_addr = str(
            (product or {}).get("maker_address") or code_info.get("factory_address") or ""
        )
        if not doc_addr:
            from app.a2_registry.drive_import.shipping_decl import decl_factories

            same = [
                str(f.get("address") or "")
                for f in decl_factories().values()
                if f.get("address")
                and company_core(str(f.get("name") or "")) == company_core(doc_name)
            ]
            doc_addr = same[0] if len(set(same)) == 1 else ""
        if doc_addr:
            detail["notes"].append("서류에 주소가 없어 수입신고서 주소로 공장 비교")
    choice = choose_factory(
        doc_name, doc_addr, facs, past_codes, prefer_past, ctx.addr_min_score, ctx.addr_min_gap
    )
    detail["candidates"] = choice.candidates
    # 비교에 쓴 주소·'어느 자료 주소인지'를 근거 창에 그대로 보이게(12/04 LSY)
    detail["notes"] = [
        *detail["notes"],
        f"공장 비교에 쓴 주소: {doc_addr}"
        if doc_addr
        else "공장 비교에 쓸 주소 없음(서류·수입신고서 모두)",
        *choice.notes,
    ]
    detail["address"] = detail["address"] or doc_addr
    # 화면에 '어떤 기준으로 골랐나'를 보여 주기 위한 값(12/01: 유사도 숫자만 떠서 실무자가 알기 어려움)
    detail["rule"] = {
        "min_score": ctx.addr_min_score,
        "min_gap": ctx.addr_min_gap,
        "prefer_past": bool(prefer_past),
    }
    note = " / ".join(choice.notes)
    source_note = {
        "mfds": "식약처 등록 공장",
        "registry": "탭 2 등록 해외제조업소(확인 필요)",
        "site": "수입식품정보마루 업소명 찾기",
    }.get(src, "가상 공장 목록(samples)")
    rule_ev = Evidence(source="RULE", ref="factory.choose", note=f"{source_note}: {note}")
    if choice.code:
        row.set_ai(
            C_MAKER,
            join_maker(doc_name, choice.code),
            [co_ev, rule_ev],
            flag="need_check" if choice.need_check else "ok",
            memo=note if choice.need_check else "",
        )
    elif known := _known_candidate(choice.candidates or facs, ctx, row.shipper_id):
        # 같은 이름 공장이 여럿인데 주소로 못 골랐을 때: 이 화주 탭 2 실적·신고서에 나온 코드가 하나면 그것(12/04 LSY)
        row.set_ai(
            C_MAKER,
            join_maker(doc_name, known),
            [
                co_ev,
                rule_ev,
                ev("RULE", known, "같은 이름 공장 중 탭 2 실적·수입신고서에 나온 코드"),
            ],
            flag="need_check",
            memo=f"{note} / 탭 2에 나온 코드 {known} 사용, 확인 필요".strip(" /"),
        )
    else:
        row.set_ai(C_MAKER, doc_name, [co_ev, rule_ev], flag="need_check", memo=note)
    row.set_note(TAG_MAKER, None)
    return detail


SPEC_COND_RE = re.compile(
    r"(\d+(?:\.\d+)?)\s*(cm|㎝|mm|㎜|ml|mL|㎖|L|ℓ|리터)?\s*(이상|미만|이하|초과)", re.IGNORECASE
)
# 단위 없이 '(2.5 이상)'만 적힌 성적서 비고(12/05 B사)는 깊이 cm로 본다(성적서 관행: 깊이 2.5cm 기준) — 확인 필요
SPEC_REPORT_NOTE = "시험성적서 검체 구분 — 확인 필요"


def spec_conditions(text: str) -> list[str]:
    """성적서 검체 글자('볼 *2.5cm이상: 도자기제') → ['깊이 2.5cm 이상']. 길이 단위는 깊이, 부피 단위는 용량."""
    out: list[str] = []
    for num, unit, cmp in SPEC_COND_RE.findall(text or ""):
        unit = unit or "cm"
        u = unit.lower()
        kind = "깊이" if u in ("cm", "㎝", "mm", "㎜") else "용량"
        unit_txt = {
            "㎝": "cm",
            "㎜": "mm",
            "ℓ": "L",
            "리터": "L",
            "l": "L",
            "㎖": "mL",
            "ml": "mL",
        }.get(u, unit)
        v = f"{kind} {num}{unit_txt} {cmp}"
        if v not in out:
            out.append(v)
    return out


def _part_label(part: str | None) -> str:
    """검체 부위 이름만: 기준 태그·'*'·':' 뒤·깊이/용량 조건 글자를 뺀다. 이름 속 숫자('3인용 BOWL')는 남긴다(12/08)."""
    t = re.split(r"[*:]", _UNIT_TAG.sub("", part or ""))[0]
    t = SPEC_COND_RE.sub("", t)
    t = re.sub(r"\(\s*\)", "", t)
    return re.sub(r"\s+", " ", t).strip(" (")


ROW_NAME_SPEC_NOTE = "제품명 글자의 깊이·용량(성적서·이력에 없어 제품명에서 읽음) — 확인 필요"


def _spec_src(note: str) -> str:
    """근거 출처: 제품명 글자에서 읽었으면 RULE, 아니면 시험성적서."""
    return "RULE" if note.startswith(ROW_NAME_SPEC_NOTE) else "TEST_REPORT"


def _spec_from_row_name(row: HistoryRow) -> tuple[str, str] | None:
    """영문·한글 제품명에 적힌 깊이·용량('STONEWARE (PALM BOWL) 2.5미만'). 조건이 하나로 모일 때만(12/08 LSY)."""
    for col in (C_NAME_EN, C_NAME_KO):
        conds = spec_conditions(row.text(col))
        if len(conds) == 1:
            return conds[0], f"{ROW_NAME_SPEC_NOTE}: {col}"
    return None


def _law_or_rule_table(ctx: JudgeContext) -> dict | None:
    t = ctx.rule(RULE_KEY_SPEC)
    if isinstance(t, dict) and t:
        return t
    from app.a3_judge.spec_class.law_table import law_spec_table

    return law_spec_table() or None


def report_spec_pairs(row: HistoryRow, ctx: JudgeContext) -> list[tuple[str, str]]:
    """성적서 검체의 (부위, 재질 구분) 목록 — 세트 행 나누기(spec_split)도 쓴다(12/09)."""
    out: list[tuple[str, str]] = []
    for no in _row_record_nos(row, ctx):
        rec = next((r for r in ctx.records if r.record_no == no), None)
        for sp in rec.sample_parts if rec else []:
            part = _part_label(sp.part)
            for c in spec_conditions(f"{sp.part} {sp.material}") or unit_conditions(
                sp.part, [sp.material or "", *rec.materials], _law_or_rule_table(ctx)
            ):
                if (part, c) not in out:
                    out.append((part, c))
    return out


def _report_spec_candidates(row: HistoryRow, ctx: JudgeContext) -> list[str]:
    """성적서 검체의 재질 구분 후보 '부위 → 구분'(하나로 못 좁힐 때 담당자가 고르게, 12/05)."""
    out: list[str] = []
    for part, c in report_spec_pairs(row, ctx):
        item = f"{part or '검체'} {c}"
        if item not in out:
            out.append(item)
    return out


# 검체 부위 이름 ↔ 서류 영문명 낱말(12/05: 성적서는 '볼·접시', 서류 영문명은 'BOWL·PLATE')
PART_WORDS = {
    "볼": ("BOWL",),
    "접시": ("PLATE", "DISH"),
    "컵": ("CUP", "MUG"),
    "뚜껑": ("LID",),
    "숟가락": ("SPOON",),
}


def _color_words(color: str) -> set[str]:
    """'연보라색(BLUE BELL PUPPLE)' → {'연보라색', 'BLUEBELLPUPPLE', 'BLUE', 'BELL', 'PUPPLE'}(2자 이상)."""
    out = {w for w in re.split(r"[()\s,/]+", (color or "").upper()) if len(w) > 1}
    inner = re.findall(r"\(([^)]*)\)", (color or "").upper())
    out |= {re.sub(r"\s", "", i) for i in inner if i.strip()}
    return out


def color_words_in(color: str, up: str) -> bool:
    return any(w in up for w in _color_words(color) if len(w) > 2)


def _part_name_hits(part: str, text: str) -> bool:
    """검체 부위 이름 전체가 제품명에 그대로 있나('MERINGUE BOWL' ↔ 'STONEWARE (MERINGUE BOWL)', 12/08)."""
    pu = re.sub(r"\s", "", part.upper())
    return len(pu) >= 4 and pu in re.sub(r"\s", "", text.upper())


def _part_word_hits(part: str, text: str) -> bool:
    """부위 이름의 낱말(종류 낱말 BOWL·접시 등은 빼고 4자 이상, 예: 'NECTAR SPOON'의 NECTAR)이 제품명에 있나(12/08).
    같은 낱말을 가진 검체가 여러 구분이면 위에서 하나로 모이지 않아 쓰지 않는다."""
    kinds = {w for k, vs in PART_WORDS.items() for w in (k, *vs)}
    up = re.sub(r"\s", "", text.upper())
    words = [w for w in re.findall(r"[A-Z가-힣]{4,}", part.upper()) if w.rstrip("S") not in kinds]
    return any(w in up for w in words)


def _part_hits(part: str, text: str) -> bool:
    """부위 종류 낱말이 같은가: 볼·접시·숟가락(한글) 또는 BOWL·PLATE·SPOON(영문)이 부위와 제품명에 같이 있으면(12/08:
    B사 성적서 부위가 'MERINGUE BOWL'·'COOL MINT 접시'처럼 영문·색 이름 + 종류라 종류 낱말로도 맞춘다)."""
    up = re.sub(r"\s", "", text.upper())
    if not part:
        return False
    if part in text:
        return True
    words: set[str] = set()
    for k, vs in PART_WORDS.items():
        if k in part or any(re.search(rf"\b{v}S?\b", part.upper()) for v in vs):
            words |= {k, *vs}
    return any(w in up for w in words)


_UNIT_TAG = re.compile(r"\[단위\s*([^\]]+)\]")


def unit_conditions(sample_text: str, materials: list[str], table: dict | None) -> list[str]:
    """검체 부위에 남긴 시험 기준 단위('[단위 µg/cm2]') → 공전 표에서 그 단위를 쓰는 깊이 조건(12/07 LSY).
    예: 유리제 납·카드뮴이 ㎍/㎠(면적당)면 표의 '깊이 2.5cm 미만' 행. 표가 없거나 갈리면 []."""
    from app.a3_judge.spec_class.family import families_in
    from app.a3_judge.spec_class.law_table import spec_for_test, unit_kind

    m = _UNIT_TAG.search(sample_text or "")
    fams = families_in(materials)
    if not m or not table or len(fams) != 1:
        return []
    unit, *lim_txt = [x.strip() for x in m.group(1).split("|")]
    kind = unit_kind(unit)
    limits = {}
    for x in lim_txt:  # '납 8' → {'납': 8.0}
        if (p := re.match(r"(\S+)\s+([\d.]+)", x)) is not None:
            limits[p.group(1)] = float(p.group(2))
    heat = None
    if fams[0] == "유리제":
        heat = any("가열조리용" in x and "이외" not in x for x in materials) or None
    cond = spec_for_test(fams[0], kind, table, heat, limits) if kind else ""
    return [cond] if cond else []


def _spec_items(
    row: HistoryRow, ctx: JudgeContext, table: dict | None = None
) -> tuple[str, str, list[tuple[str, str, str, str]]]:
    """(제품 글자, 띄어쓰기 없앤 대문자, [(구분, 부위, 색, 실적번호)]) — 이 행 실적 성적서 검체."""
    # 모델 칸도 본다(12/08 LSY: B사는 모델 = 영문 품명인 행이 있음)
    text = " ".join([*(row.text(c) for c in (C_NAME_KO, C_NAME_EN, COLOR_COLUMN)), row.model or ""])
    up = re.sub(r"\s", "", text.upper())
    items: list[tuple[str, str, str, str]] = []  # (구분, 부위, 색, 실적번호)
    for no in _row_record_nos(row, ctx):
        rec = next((r for r in ctx.records if r.record_no == no), None)
        for sp in rec.sample_parts if rec else []:
            part = _part_label(sp.part)
            if u := _UNIT_TAG.search(sp.part or ""):
                part = f"{part} · 기준 {u.group(1).replace('|', '·').strip()}".strip(" ·")
            conds = (
                spec_conditions(f"{sp.part} {sp.material}")
                or spec_conditions(rec.spec_class)
                or (
                    unit_conditions(sp.part, [sp.material or "", *rec.materials], table)
                    if engine.spec_from_test_limits_of(ctx.settings)  # ② 기업 설정(JUJ)
                    else []
                )
            )
            for c in conds:
                items.append((c, part, sp.color or "", no))
    return text, up, items


def _named_items(
    items: list[tuple[str, str, str, str]], text: str
) -> list[tuple[str, str, str, str]]:
    """제품명 속 이름(MERINGUE 등)·부위 낱말에 맞는 검체만."""
    return [
        x
        for x in items
        if _part_name_hits(x[1].split(" · ")[0], text)
        or _part_word_hits(x[1].split(" · ")[0], text)
    ]


def set_spec_parts(row: HistoryRow, ctx: JudgeContext) -> list[tuple[str, str]]:
    """세트 행(재질 구분이 여러 개로 나온 행)의 (부위, 구분) — 세트 행 나누기(spec_split, 12/09)용."""
    text, _up, items = _spec_items(row, ctx, _law_or_rule_table(ctx))
    out: list[tuple[str, str]] = []
    for c, part, _color, _no in _named_items(items, text):
        if (part, c) not in out:
            out.append((part.split(" · ")[0], c))
    return out


def _spec_from_reports(
    row: HistoryRow, ctx: JudgeContext, table: dict | None = None
) -> tuple[str, str] | None:
    """이 행 실적(행 칸·이력·탭 2 실적 모델 목록)의 성적서 검체에서 재질 구분 찾기(12/04).
    검체가 여러 구분이면 ① 검체 부위(볼·접시 / BOWL·PLATE)가 제품명에 든 것 ② 그래도 여럿이면 검체 색이
    행 색상·제품명에 든 것(12/05 B사 성적서: 부위·색마다 검체). 하나로 안 좁혀지면 None(후보는 비고에)."""
    text, up, items = _spec_items(row, ctx, table)
    if not items:
        return None

    def one(xs: list[tuple[str, str, str, str]]) -> bool:
        return len({x[0] for x in xs}) == 1

    if not one(items):
        # 부위+색 둘 다 맞는 검체 → 부위만 → 색만 순서(12/05: 성적서 검체는 색·부위·깊이가 짝)
        def color_hit(x: tuple[str, str, str, str]) -> bool:
            return any(w in up for w in _color_words(x[2]) if len(w) > 2)

        for pick in (
            [
                x for x in items if _part_name_hits(x[1].split(" · ")[0], text)
            ],  # 부위 이름 그대로(12/08)
            [x for x in items if _part_word_hits(x[1].split(" · ")[0], text)],  # 이름 낱말(12/08)
            [x for x in items if _part_hits(x[1], text) and color_hit(x)],
            [x for x in items if _part_hits(x[1], text)],
            [x for x in items if color_hit(x)],
        ):
            if pick and one(pick):
                items = pick
                break
        else:
            # 제품명 속 이름(MERINGUE/CAMOMILLE …)에 맞는 검체가 여러 구분이면 그 구분을 모두 넣는다(12/08 LSY).
            # 세트 제품이면 구분이 여럿일 수 있다 — 노란 확인 칸, 어느 검체에서 왔는지 근거에
            named = _named_items(items, text)
            if not named:
                return None
            conds = list(dict.fromkeys(x[0] for x in named))
            parts = ", ".join(dict.fromkeys(f"{x[1]}({x[0]})" for x in named))
            nos = ", ".join(dict.fromkeys(x[3] for x in named))
            return " / ".join(
                conds
            ), f"{SPEC_REPORT_NOTE}: 실적 {nos} 제품명 속 이름의 검체 {parts}"
    c, part, color, no = items[0]
    detail = f" 검체 '{part}'" if part else ""
    if color and color_words_in(color, up):
        detail += f" · 색 {color}"
    return c, f"{SPEC_REPORT_NOTE}: 실적 {no}{detail}"


def _multi_spec_note(value: str, note: str) -> str | None:
    """재질 구분이 여러 개(' / ')로 들어간 행의 비고 한 줄(12/09 LSY): 무엇이 문제인지 비고에서 바로 보이게."""
    vals = [v for v in value.split(" / ") if v.strip()]
    if len(vals) < 2:
        return None
    parts = note.split("검체 ", 1)[1] if "검체 " in note else " / ".join(vals)
    return f"재질 구분 {len(vals)}가지 동시 해당({parts}) — 세트면 실적접수번호 칸에서 구분마다 맞추기, 아니면 하나 고르기"


FILE_SPEC_NOTE = "드라이브 사진·라벨 파일 이름의 깊이(예: '…(MARINE+BOWL)+2.5미만') — 확인 필요"


def _spec_from_file_names(row: HistoryRow, ctx: JudgeContext) -> tuple[str, str] | None:
    """사진·라벨 파일 이름 = 제품 영문명 + 깊이(12/05 B사). 이름(영문·숫자만 비교)이 행 영문명과 같거나
    한쪽이 다른 쪽을 포함(8자 이상)하고, 파일 위 실적번호가 있으면 행 실적과 같은 것. 구분이 하나로 모일 때만."""
    from app.a3_judge.material.unmodeled import name_key

    en = name_key(row.text(C_NAME_EN))
    if len(en) < 4 or not ctx.photo_specs:
        return None
    nos = set(_row_record_nos(row, ctx))
    hits: dict[str, str] = {}
    for it in ctx.photo_specs:
        k = name_key(str(it.get("name") or ""))
        if not k or not (k == en or (min(len(k), len(en)) >= 8 and (k in en or en in k))):
            continue
        rno = str(it.get("record_no") or "")
        if rno and nos and rno not in nos:
            continue
        hits.setdefault(str(it.get("spec")), rno)
    if len(hits) != 1:
        return None
    ((sp, rno),) = hits.items()
    return sp, FILE_SPEC_NOTE + (f": 실적 {rno} 폴더" if rno else "")


REPORT_COLOR_NOTE = "실적 시험성적서 검체 색(색상 칸이 비어 있을 때만) — 확인 필요"
COLOR_CAND = "색 후보: "  # 화면 근거 창이 후보로 묶음(JudgeEvidence, 12/09 LSY)


def _color_from_report(row: HistoryRow, ctx: JudgeContext) -> None:
    """B사 색상 칸(재질 다음)이 비었으면 실적 성적서 검체 색으로(12/05 LSY: 실무는 성적서에서 색을 가져옴).
    검체 색이 하나면 그 색, 여럿이면 행 제품명에 든 색만(하나로 모일 때). 서류 색은 덮지 않는다."""
    if COLOR_COLUMN not in row.cells and not ctx.rule("group_by_color", False):
        return
    cell = row.cells.get(COLOR_COLUMN)
    # 서류 색·담당자 값은 덮지 않음. 예전에 성적서에서 채운 값은 다시 계산(후보 근거를 채우려고, 12/09 LSY)
    from_report = bool(
        cell
        and cell.final_value is None
        and any(e.note.startswith(REPORT_COLOR_NOTE) for e in cell.evidence)
    )
    if cell and cell.value and not from_report:
        return
    colors: dict[str, str] = {}  # 색 기본 이름 → 표기(긴 것)
    parts: dict[str, list[str]] = {}  # 색 표기 → 검체 부위(근거 창 후보에 보임, 12/09 LSY)
    no_hit = ""
    for no in _row_record_nos(row, ctx):
        rec = next((r for r in ctx.records if r.record_no == no), None)
        for sp in rec.sample_parts if rec else []:
            c = (sp.color or "").strip()
            if c:
                base = re.sub(r"\(.*?\)|\s", "", c)
                if len(c) > len(colors.get(base, "")):
                    colors[base] = c
                part = _UNIT_TAG.sub("", sp.part or "").strip()
                if part and part not in parts.setdefault(base, []):
                    parts[base].append(part)
                no_hit = no
    if not colors:
        return
    names = row.text(C_NAME_KO) + " " + row.text(C_NAME_EN)

    def part_hit(b: str) -> bool:  # 검체 부위 이름(MERINGUE BOWL 등)이 이 행 제품명에 있나
        return any(_part_name_hits(p, names) or _part_word_hits(p, names) for p in parts.get(b, []))

    # 근거 창 후보: 실적 성적서 검체 색 전부, 제품명과 맞는 검체 먼저(12/09 LSY)
    order = sorted(colors, key=lambda b: not part_hit(b))
    cand_evs = [
        ev(
            "TEST_REPORT",
            no_hit,
            f"{COLOR_CAND}{colors[b]}"
            + (
                f" (검체 {', '.join(parts[b])}{' · 제품명과 맞음' if part_hit(b) else ''})"
                if parts.get(b)
                else ""
            ),
        )
        for b in order
    ]
    picked = colors
    if len(colors) > 1:
        up = re.sub(r"\s", "", names.upper())
        by_part = {b: c for b, c in colors.items() if part_hit(b)}
        picked = (
            by_part
            if len(by_part) == 1
            else {b: c for b, c in colors.items() if color_words_in(c, up) or b in up}
        )
    # 세트 색(제품명 'MERINGUE/CAMOMILLE/NUTMEG BABY'): 검체 색 칸의 'A/B/C' 묶음이 제품명에 통째로 있으면 그 묶음(12/09 LSY)
    up_all = re.sub(r"\s", "", names.upper())
    combos = {
        t: b
        for b, c in colors.items()
        for t in (x.strip() for x in c.split(","))
        if "/" in t and re.sub(r"\s", "", t.upper()) in up_all
    }
    if combos:
        t = max(combos, key=len)  # 가장 긴 묶음(A/B/C가 A/B보다 먼저)
        picked = {combos[t]: t}
    if len(picked) != 1:
        return  # 하나로 못 고르면 칸을 건드리지 않음(12/09: 빈 노란 칸이 너무 늘어 되돌림)
    ((base, color),) = picked.items()
    why = f" · 검체 {', '.join(parts[base])}" if parts.get(base) else ""
    why += " · 제품명과 맞는 검체 색" if len(colors) > 1 else " · 성적서 검체 색이 하나"
    note = f"{REPORT_COLOR_NOTE}: 실적 {no_hit}{why}"
    row.set_ai(
        COLOR_COLUMN,
        color,
        [ev("TEST_REPORT", no_hit, note), *cand_evs],
        flag="need_check",
        memo=note,
    )


LAW_REF = "law_report"
REPORT_GAP = "report_gap"  # 성적서에 없는 시험 항목 — 화면에서 직접 넣기(12/09 LSY)


def _law_decided(row: HistoryRow) -> bool:
    cell = row.cells.get(C_SPEC)
    return bool(cell and cell.final_value is None and any(e.ref == LAW_REF for e in cell.evidence))


def _add_memo(row: HistoryRow, text: str) -> None:
    cell = row.cells.get(C_SPEC)
    if cell is not None and text not in (cell.memo or ""):
        cell.memo = f"{cell.memo} / {text}" if cell.memo else text


def _law_samples(row: HistoryRow, ctx: JudgeContext) -> list:
    """행 실적(행 칸 → 이력 → 탭 2 순서)의 성적서 검체 중 이 행 재질의 4종에 해당하는 것. 첫 실적 하나만."""
    from app.a3_judge.spec_class import manual_items
    from app.a3_judge.spec_class.family import families_in
    from app.a3_judge.spec_class.judge_report import SampleTest, parse_tag

    fams = set(families_in(material_list(row.text(C_MATERIAL))))
    for no in _row_record_nos(row, ctx):
        rec = next((r for r in ctx.records if r.record_no == no), None)
        out = []
        for sp in rec.sample_parts if rec else []:
            if not fams & set(families_in([sp.material or ""])):
                continue
            unit, limits, results = parse_tag(sp.part)
            # 담당자가 직접 넣은 시험 항목(성적서에 없던 비소 등, 12/09 LSY) — 성적서에 있는 항목은 덮지 않음
            manual = []
            for item, mv in manual_items.items_for(row.shipper_id, no, sp.material or "").items():
                if item not in limits:
                    limits[item], results[item] = mv.limit, mv.result
                    manual.append(item)
            out.append(
                SampleTest(
                    material=sp.material,
                    part=_UNIT_TAG.sub("", sp.part or "").strip(),
                    unit=unit,
                    limits=limits,
                    results=results,
                    record_no=no,
                    model=sp.model or "",
                    manual=manual,
                )
            )
        # 시험 숫자가 하나도 없는 성적서(예전 JSON·비고에만 구분)는 이 그림을 쓰지 않고 예전 방식으로(12/08)
        if out and any(x.unit or x.limits for x in out):
            return out
    return []


def _spec_from_law(row: HistoryRow, ctx: JudgeContext, law: dict | None) -> bool:
    """시험성적서 → 재질 구분 판정 그림(spec_class/judge_report.py, 12/08). 판정했으면 True.
    값은 성적서·공전 기준. 예전 값(이력)·화주 설정은 메모로만 남긴다."""
    from app.a3_judge.spec_class.judge_report import HUMAN, OK, combine, judge_report
    from app.a3_judge.spec_class.sample_match import label_parts, pick

    samples = _law_samples(row, ctx)
    if not samples:
        return False
    # 이 행 검체만 고르기(③ 다른 제품 검체 빼기 · A사 부분품 행 · ② 세트 행, 12/09)
    picked = pick(samples, row.model, row.is_part, row.part_lines, row.text(C_NAME_EN))
    if not picked.samples:
        recs = sorted({s.record_no for s in samples if s.record_no})
        row.set_ai(
            C_SPEC,
            None,
            [ev("TEST_REPORT", r, "실적 검체와 이 행 짝짓기 실패") for r in recs],
            flag="need_input",
            memo=picked.note,
        )
        row.set_note(TAG_SPEC, picked.note)
        return True
    samples = picked.samples
    prev = row.text(C_SPEC).strip()
    results = judge_report(samples, law, prev)
    if not results:
        return False
    by_part = label_parts(results)  # ① 한 행 안 부위마다 값이 다름
    value = (by_part or combine(results)) or None
    src = str((law or {}).get("_source") or "공전 구분 표")
    evs = [ev("RULE", LAW_REF, f"재질 구분은 법령 우선(12/08 담당자 결정) · 기준: {src}")]
    for r in results:
        line = f"{r.material}: {r.outcome}" + (f" · {r.value}" if r.value else "")
        if r.basis:
            line += f" · 기준표 줄: {r.basis}"
        if r.numbers:
            line += f" · 성적서({r.record_no}) {r.numbers}"
        if r.manual:
            line += f" · 담당자 입력: {', '.join(r.manual)}"
        if r.missing:  # 무엇이 모자라 사람 확인인지 카드에 바로(12/09 LSY)
            line += f" + {', '.join(r.missing)} 근거 필요"
        evs.append(ev("TEST_REPORT", r.record_no or "spec_class", line))
        for k in (
            r.missing
        ):  # 화면이 '근거 넣기' 칸을 그릴 자리(ref = report_gap|실적|재질|항목|기준값|단위)
            lim = r.missing_limits.get(k)
            ref = f"{REPORT_GAP}|{r.record_no}|{r.material}|{k}|{'' if lim is None else f'{lim:g}'}|{r.unit}"
            evs.append(ev("RULE", ref, f"{r.material}: 성적서에 {k} 없음 — 근거 넣기"))
        for k in r.manual:
            evs.append(
                ev(
                    "MANUAL",
                    f"{REPORT_GAP}|{r.record_no}|{r.material}|{k}||{r.unit}",
                    f"{r.material}: {k} 담당자 입력",
                )
            )
    memos = [r.memo for r in results if r.memo]
    if picked.dropped_models:
        evs.append(
            ev("RULE", "spec_class", "다른 제품 검체는 뺌: " + ", ".join(picked.dropped_models))
        )
    if picked.by_part:
        evs.append(ev("RULE", "spec_class", "부분품 행: 부분품 줄과 부위가 겹치는 검체만 사용"))
    if picked.note:
        memos.append(picked.note)
    if by_part:
        memos.append("부위마다 재질 구분이 다름 — 부위별로 확인")
    if isinstance(ctx.rule(RULE_KEY_SPEC), dict) and ctx.rule(RULE_KEY_SPEC):
        memos.append("화주 설정 구분표는 재질 구분에 쓰지 않음(법령 우선, 12/08)")
    if all(
        r.outcome == OK for r in results
    ):  # 부위 이름 붙이기만으로는 노랑 안 함(12/09 노랑 과다)
        flag = "ok"
    # 기준표 줄에 있는 시험 항목(비소 등)이 성적서에 없으면 빨강 — [확인] 한 번으로 넘기지 못하게(12/09 LSY)
    elif value is None or any(r.outcome == HUMAN and (not r.value or r.missing) for r in results):
        flag = "need_input"
    else:
        flag = "need_check"
    row.set_ai(C_SPEC, value, evs, flag=flag, memo=" / ".join(memos))
    row.set_note(
        TAG_SPEC,
        None if flag == "ok" else " / ".join(m for m in memos if "쓰지 않음" not in m) or None,
    )
    return True


def _spec_from_override(row: HistoryRow, ctx: JudgeContext) -> None:
    """① 기업 설정 '실적별 재질 구분 고정'(record_spec_overrides, JUJ 12/07). 실적을 고른 뒤 행의 실적번호(·모델·재질)로
    고정 줄을 찾아 재질 구분을 정한다. 순서: 담당자 값 → 이 설정 → 같은 실적 이력 → 성적서 짐작. final_value는 덮지 않는다."""
    cell = row.cells.get(C_SPEC)
    if cell and cell.final_value is not None:
        return
    mats = row.text(C_MATERIAL)
    for no in _row_record_nos(row, ctx):
        hit = engine.spec_override_for(ctx.settings, no, row.model or "", mats)
        if hit and _law_decided(row):
            # 재질 구분은 법령 우선(12/08) — 기업 설정 고정 값은 메모로만
            if canonical(hit["spec"]) != canonical(row.text(C_SPEC)):
                _add_memo(
                    row,
                    f"기업 설정 실적별 재질 구분 고정은 '{hit['spec']}'({no}) — 법령 기준과 다름(메모만)",
                )
            return
        if hit:
            note = f"기업 설정 실적별 재질 구분 고정: {no} → {hit['spec']}"
            row.set_ai(C_SPEC, hit["spec"], [ev("RULE", "record_spec_overrides", note)], memo="")
            row.set_note(TAG_SPEC, None)
            return


SAME_RECORD_SPEC_NOTE = "같은 실적을 쓴 이력 행의 재질 구분을 따름(same_record_same_spec, 2026-11-13 담당자 요청) — 확인 필요"


def _spec_from_same_record(row: HistoryRow, ctx: JudgeContext) -> None:
    """같은 실적접수번호 = 같은 재질 구분(12/04 LSY, A기업 특이사항). 실적을 고른 뒤 재질 구분 칸이 비었으면,
    같은 실적을 쓴 다른 이력 행의 재질 구분을 따른다. 값이 하나로 모일 때만(여럿이면 두지 않음)."""
    if not ctx.rule("same_record_same_spec", True):
        return
    cell = row.cells.get(C_SPEC)
    if _law_decided(row):
        no, _ = parse_record_cell(row.text(C_RECORD))
        for h in ctx.history:
            hno, _ = parse_record_cell(h.text(C_RECORD))
            sp = h.text(C_SPEC).strip()
            if h.row_id != row.row_id and no and hno == no and sp:
                if canonical(sp) != canonical(row.text(C_SPEC)):
                    _add_memo(row, f"같은 실적({no}) 이력 행은 '{sp}' — 이력과 다름(메모만)")
                break
        return
    # 성적서(납·카드뮴 기준·검체 비고)로 정한 값은 바꾸지 않고, 같은 실적 이력 값이 다르면 메모로만 알린다(12/07 LSY).
    # 담당자 답변 12/07: A기업 202300749243 '2.5 cm 이상' 특이사항은 고려하지 않고 성적서대로 2.5 미만.
    # 예외가 필요하면 기업 설정 '실적별 재질 구분 고정'(record_spec_overrides, JUJ)으로 넣는다.
    guessed = bool(
        cell and cell.final_value is None and any(e.source == "TEST_REPORT" for e in cell.evidence)
    )
    if cell and cell.value and not guessed:
        return
    before = row.text(C_SPEC).strip() if guessed else ""
    no, _ = parse_record_cell(row.text(C_RECORD))
    if not no:
        return
    seen: dict[str, str] = {}
    for h in ctx.history:
        if h.row_id == row.row_id:
            continue
        hno, _ = parse_record_cell(h.text(C_RECORD))
        sp = h.text(C_SPEC).strip()
        if hno == no and sp:
            seen.setdefault(sp, h.row_id)
    if len(seen) != 1:
        return
    ((sp, rid),) = seen.items()
    if guessed and cell is not None:
        if canonical(before) != canonical(sp):
            extra = f"같은 실적({no}) 이력 행은 '{sp}' — 성적서 값과 다름, 확인 필요"
            cell.memo = f"{cell.memo} / {extra}" if cell.memo else extra
            cell.flag = "need_check"
        return
    note = f"{SAME_RECORD_SPEC_NOTE}: 실적 {no}"
    row.set_ai(
        C_SPEC, sp, [Evidence(source="HISTORY", ref=rid, note=note)], flag="need_check", memo=note
    )
    row.set_note(TAG_SPEC, None)


PAST_SPEC_NOTE = "같은 모델 이력의 재질 구분(재질이 같을 때만)"


def _spec_from_past(row: HistoryRow, past: HistoryRow | None) -> None:
    """같은 모델 이력 = 재질 구분 ①(12/05 LSY: 재질처럼 이력에서 끌어오기). 칸이 비었고 이력 행의
    재질이 지금 재질과 같을 때만(재질이 바뀌면 구분도 바뀔 수 있음)."""
    cell = row.cells.get(C_SPEC)
    if not past or (cell and cell.value):
        return
    sp = past.text(C_SPEC).strip()
    if not sp or sorted(material_list(past.text(C_MATERIAL))) != sorted(
        material_list(row.text(C_MATERIAL))
    ):
        return
    note = f"{PAST_SPEC_NOTE}: 이력 {past.text(C_BL)}"
    row.set_ai(C_SPEC, sp, [Evidence(source="HISTORY", ref=past.row_id, note=note)])
    row.set_note(TAG_SPEC, None)


def _spec_report_first(row: HistoryRow, ctx: JudgeContext, past: HistoryRow | None) -> None:
    """재질 구분 순서(HS 요청 12/08): 다른 칸은 같은 모델 이력이 먼저지만, 재질 구분만은 성적서(검체 부위·납·카드뮴
    기준)·파일 이름이 먼저고 그것으로 못 정할 때 같은 모델 이력을 쓴다. 담당자 값(final_value)은 건드리지 않는다.
    지난 판단에서 넣은 프로그램 값은 비우고 이 순서로 다시 고른다(이력 값이 남아 성적서가 늘 밀리던 문제)."""
    cell = row.cells.get(C_SPEC)
    if cell and cell.final_value is not None:
        _spec(row, ctx)
        return
    if cell:
        cell.ai_value, cell.evidence, cell.memo, cell.flag = None, [], "", "ok"
    _spec(row, ctx)  # ① 성적서·파일 이름
    cell = row.cells.get(C_SPEC)
    if cell and any(e.source == "TEST_REPORT" for e in cell.evidence):
        return
    keep = cell.model_copy(deep=True) if cell else None
    if cell:
        cell.ai_value, cell.evidence, cell.memo, cell.flag = None, [], "", "ok"
    _spec_from_past(row, past)  # ② 같은 모델 이력(재질이 같을 때)
    cell = row.cells.get(C_SPEC)
    if cell and any(e.source == "HISTORY" for e in cell.evidence):
        _spec(row, ctx)  # 이력 값에 모자란 입력(깊이·용량) 확인
        return
    if keep is not None:  # 이력도 없으면 ①의 결과(입력 필요 등)를 그대로
        row.cells[C_SPEC] = keep


def _spec(row: HistoryRow, ctx: JudgeContext | None = None) -> None:
    """재질 구분(RULES 11-5). 칸이 비면 자동 값 또는 '칸 입력 필요', 담당자가 적었으면 바꾸지 않고 모자란 입력만 비고에."""
    mats = material_list(row.text(C_MATERIAL))
    cell = row.cells.get(C_SPEC)
    table = ctx.rule(RULE_KEY_SPEC) if ctx else None
    basis = "기업 설정 구분표" if isinstance(table, dict) and table else ""
    if ctx:
        # 재질 구분만 법령(공전 구분 표)이 먼저(12/08 담당자 결정). 법령 표를 못 읽을 때만 화주 설정 구분표
        from app.a3_judge.spec_class.law_table import law_spec_table

        law = law_spec_table() or None
        if law:
            table, basis = law, str(law.get("_source") or "")
        # 성적서 판정 그림(12/08): 담당자 확정 값이 없으면 이력·자동 값보다 먼저
        if not (cell and cell.final_value is not None) and _spec_from_law(row, ctx, law):
            return
    j = judge_spec(mats, row.text(C_SPEC), table if isinstance(table, dict) else None)
    # 어느 기준으로 판단했는지 근거에 보인다(고시 번호, 12/07 LSY) — 개정되면 바로 알 수 있게
    spec_note = f"{j.evidence} · 기준: {basis}" if basis and j.evidence else j.evidence
    if not j.families:
        row.set_note(TAG_SPEC, None)
        return
    if j.ai_value:
        # 유리제 가열조리용 자동 값 + 성적서 납·카드뮴 기준 단위로 깊이까지(12/07 LSY): '깊이 2.5cm 미만, 가열조리용'
        depth = _spec_from_reports(row, ctx, table) if ctx and not (cell and cell.value) else None
        if not depth and not (cell and cell.value):
            depth = _spec_from_row_name(row)
        if depth and "깊이" in depth[0]:
            row.set_ai(
                C_SPEC,
                f"{depth[0]}, {j.ai_value}",
                [
                    ev("RULE", "spec_class", spec_note),
                    ev(_spec_src(depth[1]), "spec_class", depth[1]),
                ],
                flag="need_check",
                memo=depth[1],
            )
            row.set_note(TAG_SPEC, None)
            return
        # 깊이를 못 정하면 문제 칸(12/07 LSY): 유리제는 가열조리용이어도 깊이 2.5cm 이상·미만에 따라 규격이 다르다
        need = f"{'·'.join(j.families)}: 깊이(2.5cm 이상·미만 또는 평판) 입력 필요 — 성적서·이력에서 못 찾음"
        row.set_ai(
            C_SPEC, j.ai_value, [ev("RULE", "spec_class", spec_note)], flag="need_input", memo=need
        )
        row.set_note(TAG_SPEC, need)
        return
    got = _spec_from_reports(row, ctx, table) if ctx and not (cell and cell.value) else None
    if not got and ctx and not (cell and cell.value):
        got = _spec_from_file_names(row, ctx)
    if not got and not (cell and cell.value):
        got = _spec_from_row_name(row)
    if got:
        row.set_ai(
            C_SPEC,
            got[0],
            [ev(_spec_src(got[1]), "spec_class", got[1])],
            flag="need_check",
            memo=got[1],
        )
        row.set_note(TAG_SPEC, _multi_spec_note(got[0], got[1]))
        return
    if not (cell and cell.value):
        # 12/04 LSY: 재질이 유리제·도자기제·법랑·옹기류면 재질 구분은 필수 → 입력 필요(비고 ⚠️, 품목사항 막음).
        # 그 밖의 재질은 구분이 없어 이 함수 위(families 없음)에서 끝난다.
        # 비고에는 짧게(12/08 LSY). 모자란 입력·성적서 후보는 칸 메모·근거에
        short = f"재질({', '.join(j.families)})이라 재질 구분 필요"
        need = f"{short} — {j.note or '깊이·용량·용도 입력'}"
        cands = _report_spec_candidates(row, ctx) if ctx else []
        if cands:  # 성적서에 부위별로 여러 구분 → 제품에 맞는 것 고르기(세트면 모두 해당할 수 있음)
            need += f" · 성적서 후보 {len(cands)}개는 근거에"
        row.set_ai(
            C_SPEC,
            None,
            # 하나로 못 정해도 성적서 후보를 근거에 모두 남긴다 → 근거 보기에서 고를 수 있게(12/08 LSY)
            [ev("RULE", "spec_class", spec_note)]
            + [ev("TEST_REPORT", "spec_class", f"성적서 후보: {c}") for c in cands],
            flag="need_input",
            memo=need,
        )
        row.set_note(TAG_SPEC, short)
        return
    # 칸 값에 깊이가 없으면(평판도 아님) 문제 칸으로 남긴다 — 담당자가 확정한 값은 건드리지 않음(12/07 LSY)
    sp = parse_spec(row.text(C_SPEC))
    if cell and cell.final_value is None and sp.depth_cm is None and not sp.flat:
        cell.flag = "need_input"
        cell.memo = (
            cell.memo or f"{'·'.join(j.families)}: 깊이(2.5cm 이상·미만 또는 평판) 입력 필요"
        )
    row.set_note(TAG_SPEC, j.note or None)


def _label_raw_terms(row: HistoryRow, ctx: JudgeContext) -> list[str]:
    """📎 자료 확인용 라벨 글자 — 부위가 적혀 있으면 '부위=재질' 모양 그대로(서류 → 저장한 라벨 읽기)."""
    terms = label_terms_from(ctx.docs_for(row))
    if terms or not row.model:
        return terms
    from app.a3_judge.label_read.store import load

    saved = load(row.shipper_id, row.model)
    if not saved:
        return []
    # 라벨 표에서 맞춘 코드명(담당자가 고른 값 먼저)으로 비교한다(12/08 LSY: 초록 표에서 맞춰도 오타 원문
    # '무작적유리제(오본용)'으로 비교해 📎 자료 확인 경고가 안 없어지던 문제). 부위는 남긴다.
    from app.a3_judge.ai_material.learn import apply_memory
    from app.a3_judge.material.source_review import split_part

    out = []
    for t in apply_memory(row.shipper_id, [t for t in saved.terms if t]):
        raw = str(t.get("raw") or "")
        code = str(t.get("code_name") or "")
        part, _ = split_part(raw)
        out.append(f"{part}={code}" if part and code else code or raw)
    return [t for t in out if t] or ([saved.material_text] if saved.material_text else [])


def product_for(row: HistoryRow, ctx: JudgeContext) -> dict | None:
    """행의 수입신고서(등록 제품). 모델이 같으면 그것. 없으면 영문 제품명으로(12/04 B사: 검역이력 모델은
    숫자 품목코드인데 수입신고서 모델 칸은 영문 품명이라 모델로는 안 맞음).
    영문명은 ① 대문자·영문·숫자만 남겨 같은 것 → ② 한쪽이 다른 쪽을 포함(6자 이상)하는 것. 후보가 하나일 때만
    고른다(여러 개면 고르지 않음, 보수적)."""
    linked = ctx.product_links.get(row.model.upper()) if row.model else None
    if linked:  # 담당자가 [근거] 창에서 고른 신고서가 먼저(12/04)
        from app.a3_judge.product_link.service import product_key

        hit = next((p for p in ctx.products.values() if product_key(p) == linked), None)
        if hit:
            return hit
    hit = ctx.products.get(row.model.upper()) if row.model else None
    if hit:
        return hit
    hit = _by_item_code(row, ctx)
    if hit:
        return hit
    hit = _by_record_no(row, ctx)
    if hit:
        return hit
    key = name_key(row.text(C_NAME_EN))
    if len(key) < 4:
        return _by_name_ko(row, ctx)

    def keys(p: dict) -> set[str]:
        return {
            k
            for k in (name_key(str(p.get("model", ""))), name_key(str(p.get("product_en", ""))))
            if k
        }

    same = [p for p in ctx.products.values() if key in keys(p)]
    if not same:
        # ①-2 괄호 안 이름(12/04: 탭 2는 'STONEWARE (WHITE SET)'의 괄호 안 'WHITE SET'만 모델로 읽음 — 모든 제품 공통).
        # 한쪽의 괄호 안 이름이 다른 쪽 이름(또는 괄호 안 이름)과 같으면 같은 제품.
        mine = {key, *_paren_keys(row.text(C_NAME_EN))} - {""}
        same = [
            p
            for p in ctx.products.values()
            if mine
            & (
                keys(p)
                | {k for f in ("model", "product_en") for k in _paren_keys(str(p.get(f, "")))}
            )
        ]
    if not same:
        same = [
            p
            for p in ctx.products.values()
            if any(len(k) >= 6 and (k in key or key in k) for k in keys(p))
        ]
    uniq = list({str(p.get("receipt_no") or id(p)): p for p in same}.values())
    if len(uniq) == 1:
        return uniq[0]
    if uniq:
        return _same_content(uniq)
    # ③ 낱말 겹침(12/04 B사: CI 'STONEWARE DINNER SET WHITE' ↔ 신고서 'STONEWARE (WHITE SET)').
    # 숫자뿐인 낱말·한 글자는 빼고, 2개 이상 겹친 것 중 가장 많이 겹친 것. 동점이면 재질·한글명이 같을 때만.
    mine = _name_words(row.text(C_NAME_EN))
    scored = [
        (max(len(mine & _name_words(str(p.get(f, "")))) for f in ("model", "product_en")), p)
        for p in ctx.products.values()
    ]
    top = max((n for n, _ in scored), default=0)
    if top < 2:
        return _by_name_ko(row, ctx)
    return _same_content([p for n, p in scored if n == top])


KO_NAME_NOTE = "한글 품명(괄호 안 이름 포함)이 같은 수입신고서로 연결 — 확인 필요"


def _ko_keys(text: str) -> set[str]:
    """한글 품명 비교 열쇠: 전체와 괄호 안 이름(한글·영문·숫자만, 2자 이상).
    '전기밥솥부속품(내솥)' → {'전기밥솥부속품내솥', '내솥'}. 'INNER POT (불소수지코팅)'의 괄호처럼 재질 글자도 들어갈 수 있어
    한 후보로만 좁혀질 때만 쓴다."""
    norm = lambda t: re.sub(r"[^0-9A-Z가-힣]", "", (t or "").upper())  # noqa: E731
    parts = [text or "", *re.findall(r"\(([^()]+)\)", text or "")]
    return {k for k in (norm(t) for t in parts) if len(k) >= 2}


def _by_name_ko(row: HistoryRow, ctx: JudgeContext) -> dict | None:
    """④ 한글 품명(12/04 A사: 선적서류는 'INNER POT', 탭 2 신고서는 '…(내솥)'처럼 한글 이름만 있음).
    행 한글 제품명(괄호 안 포함)과 신고서 product_ko(괄호 안 포함)가 겹치고 같은 부분품 구분일 때, 후보 하나만."""
    mine = _ko_keys(row.text(C_NAME_KO))
    if not mine:
        return None
    same = [p for p in ctx.products.values() if mine & _ko_keys(str(p.get("product_ko", "")))]
    uniq = list({str(p.get("receipt_no") or id(p)): p for p in same}.values())
    hit = uniq[0] if len(uniq) == 1 else (_same_content(uniq) if uniq else None)
    return {**hit, "_match_note": KO_NAME_NOTE} if hit else None


def _paren_keys(text: str) -> set[str]:
    """괄호 안 이름들(name_key, 4자 이상). 'STONEWARE (WHITE SET)' → {'WHITESET'}."""
    return {
        k for k in (name_key(t) for t in re.findall(r"\(([^()]+)\)", text or "")) if len(k) >= 4
    }


def _name_words(text: str) -> set[str]:
    return {
        w for w in re.split(r"[^0-9A-Z]+", (text or "").upper()) if len(w) > 1 and not w.isdigit()
    }


OWN_RECORD_NOTE = (
    "이 제품 자체의 실적접수번호(이력·드라이브 실적 폴더) — 제품마다 실적이 따로인 화주"
)


def _is_item_code(model: str) -> bool:
    """모델 칸이 숫자뿐(품목코드)인 행 = 제품마다 실적이 따로인 화주(B사 모양). 탭 4 기준 칸과 같은 판단."""
    m = (model or "").strip()
    return not m or m.isdigit()


def _own_record(
    row: HistoryRow, ctx: JudgeContext, mats: list[str], code: str
) -> tuple[str, str] | None:
    """품목코드 행은 '가장 포괄적인 실적'을 새로 고르지 않고 그 제품의 실적번호를 그대로 쓴다(12/04 LSY:
    B사는 거의 제품마다 실적이 달라 실적번호로 신고건을 나눔). 유효·같은 공장(코드 알 때)·재질 포함(재질 알 때)일
    때만. 여러 개면 고르지 않는다."""
    if not _is_item_code(row.model):
        return None
    ok: list[str] = []
    for no in _row_record_nos(row, ctx):
        rec = next((r for r in ctx.records if r.record_no == no), None)
        if not rec or record_status(rec, ctx.today) == "만료":
            continue
        if code and rec.factory_code and rec.factory_code != code:
            continue
        if mats and not covers_materials(mats, rec):
            continue
        ok.append(no)
    return (ok[0], OWN_RECORD_NOTE) if len(ok) == 1 else None


def _row_record_nos(row: HistoryRow, ctx: JudgeContext) -> list[str]:
    """행의 실적접수번호: 행 칸 → 같은 모델 과거 이력 칸 → 이 모델이 든 탭 2 실적 순서."""
    nos: list[str] = []
    texts = [row.text(C_RECORD)] + [
        h.text(C_RECORD)
        for h in ctx.history
        if row.model and h.row_id != row.row_id and h.model.upper() == row.model.upper()
    ]
    for t in texts:
        for part in re.split(r"[,/\n]", t or ""):
            no, _ = parse_record_cell(part)
            if no and no not in nos:
                nos.append(no)
    # 탭 2 실적의 모델 목록(A사: 드라이브 모델 폴더 이름)에 이 모델이 있으면 그 실적번호도(12/04:
    # 폴더 이름 = 모델인데 수입신고서 JSON 모델 칸이 달라 못 잇던 문제)
    mk = name_key(row.model or "")
    if mk:
        for r in ctx.records:
            if r.record_no not in nos and mk in {name_key(m) for m in r.products}:
                nos.append(r.record_no)
    return nos


def _by_record_no(row: HistoryRow, ctx: JudgeContext) -> dict | None:
    """실적접수번호로 수입신고서 찾기(12/04 B사: 드라이브 폴더가 실적번호별). 같은 접수번호 신고서 →
    그 실적의 인정 모델(탭 2 이름) 신고서. 여럿이면 내용이 같을 때만(_same_content)."""
    for no in _row_record_nos(row, ctx):
        cands = [p for p in ctx.products.values() if str(p.get("receipt_no") or "") == no]
        if not cands:
            rec = next((r for r in ctx.records if r.record_no == no), None)
            names = {name_key(m) for m in (rec.products if rec else [])} - {""}
            cands = [
                p
                for p in ctx.products.values()
                if names
                & {name_key(str(p.get("model") or "")), name_key(str(p.get("product_en") or ""))}
            ]
        uniq = {id(p): p for p in cands}.values()
        hit = _same_content(list(uniq)) if uniq else None
        if hit:
            return hit
    return None


ITEM_CODE_NOTE = "선적서류 수입신고서 품목코드로 연결(글자 읽기 값일 수 있음, 확인 필요)"
ITEM_NAME_RATIO = 0.85  # OCR 오타 허용 정도(12/04, 진단 2건 기준 — 실제 자료로 조정 필요)


def _by_item_code(row: HistoryRow, ctx: JudgeContext) -> dict | None:
    """B사: 행 모델 = 14자리 품목코드 → 선적서류 수입신고서의 영문명 → 탭 2 제품(12/04).
    OCR 오타(줄 왼쪽 잘림 'NEWARE' 등)가 있으므로 ① 이름 같음 ② 한쪽 끝이 같음(6자 이상) ③ 비슷함(0.85 이상).
    후보가 하나일 때만 고른다. 고른 제품에는 '_match_note'를 붙여 근거에 '확인 필요'를 남긴다."""
    from difflib import SequenceMatcher

    code = re.sub(r"\s", "", row.model or "")
    if not re.fullmatch(r"\d{10,14}", code):
        return None
    # ⓪ 탭 2 신고서 이름 안에 품목코드가 그대로 있음(12/04 B사 JSON: '주방용품 / 0095500040002') → 확실
    direct = [
        p
        for p in ctx.products.values()
        if any(
            code in re.findall(r"\d{10,14}", str(p.get(f, "")))
            for f in ("product_ko", "product_en")
        )
    ]
    direct = list({str(p.get("receipt_no") or id(p)): p for p in direct}.values())
    if len(direct) == 1:
        return direct[0]
    if direct:
        return _same_content(direct)
    info = ctx.item_codes.get(code)
    en = name_key(str((info or {}).get("name_en", "")))
    if len(en) < 4:
        return None

    def keys(p: dict) -> set[str]:
        return {name_key(str(p.get(f, ""))) for f in ("product_en", "model")} - {""}

    prods = list(ctx.products.values())
    tests = [
        lambda k: k == en,
        lambda k: len(en) >= 6 and (k.endswith(en) or en.endswith(k)),
        lambda k: SequenceMatcher(None, k, en).ratio() >= ITEM_NAME_RATIO,
    ]
    for t in tests:
        same = [p for p in prods if any(t(k) for k in keys(p))]
        uniq = list({str(p.get("receipt_no") or id(p)): p for p in same}.values())
        if len(uniq) == 1:
            return {**uniq[0], "_match_note": ITEM_CODE_NOTE}
        if uniq:
            hit = _same_content(uniq)
            return {**hit, "_match_note": ITEM_CODE_NOTE} if hit else None
    # ④ 한 품목에 여러 색·이름이 '/'로 묶인 경우(12/07 B사: 'STONEWARE (MERINGUE/CAMOMILLE/NUTMEG BABY)')
    # 탭 2 신고서는 색마다 따로라 이름 전체로는 안 맞는다 → 갈래 이름 중 하나라도 들어 있는 신고서들.
    # 재질·한글명이 모두 같을 때만 고른다(_same_content, 보수적).
    parts = slash_variants(str((info or {}).get("name_en", "")))
    if len(parts) >= 2:
        same = [p for p in prods if any(v in k for k in keys(p) for v in parts)]
        uniq = list({str(p.get("receipt_no") or id(p)): p for p in same}.values())
        hit = uniq[0] if len(uniq) == 1 else (_same_content(uniq) if uniq else None)
        if hit:
            return {**hit, "_match_note": f"{ITEM_CODE_NOTE} · '/'로 묶인 이름 중 하나로 연결"}
    return None


def slash_variants(name_en: str) -> list[str]:
    """'STONEWARE (MERINGUE/CAMOMILLE/NUTMEG BABY)' → ['MERINGUE', 'CAMOMILLE', 'NUTMEG'](비교 열쇠, 4자 이상).
    괄호 안(없으면 전체)을 '/'로 나눠 각 갈래의 첫 낱말. 갈래가 하나면 []."""
    m = re.search(r"\(([^)]*/[^)]*)\)", name_en or "")
    body = m.group(1) if m else (name_en or "")
    if "/" not in body:
        return []
    out = []
    for part in body.split("/"):
        words = re.findall(r"[A-Za-z0-9]+", part)
        k = name_key(words[0]) if words else ""
        if len(k) >= 4 and k not in out:
            out.append(k)
    return out


def _same_content(cands: list[dict]) -> dict | None:
    """후보가 여럿이어도 재질·한글명이 모두 같으면 어느 것을 써도 결과가 같다 → 가장 최근 신고서. 다르면 고르지 않음."""
    sig = {
        (tuple(sorted(map(str, c.get("materials") or []))), str(c.get("product_ko") or ""))
        for c in cands
    }
    if len(sig) != 1:
        return None
    return max(cands, key=lambda c: str(c.get("receipt_date") or ""))


def _decl_for(
    row: HistoryRow, product: dict | None, ctx: JudgeContext
) -> tuple[str, list[str]] | None:
    """📎 자료 확인용 수입신고서: 모델이 있으면 그 모델 최근 신고서, 없으면 영문 제품명이 같은 신고서(12/04)."""
    if not product and not row.model:
        key = name_key(row.text(C_NAME_EN))
        same = [
            p
            for p in ctx.products.values()
            if key and name_key(str(p.get("product_en", ""))) == key
        ]
        product = same[0] if len(same) == 1 else None  # 여러 개면 고르지 않는다(보수적)
    if not product:
        return None
    return str(product.get("receipt_no") or ""), list(product.get("materials") or [])


def _source_review(row: HistoryRow, product: dict | None, ctx: JudgeContext) -> dict:
    out = source_review(
        ctx.today,
        row.model,
        row.text(C_NAME_EN),
        _decl_for(row, product, ctx),
        _label_raw_terms(row, ctx),
        material_list(row.text(C_MATERIAL)),
        ctx.aliases,
        ctx.known_materials,
    )
    # 재질 칸이 신고서·성적서·담당자 값으로 정해졌고 차이가 라벨 쪽에서만 나면 '참고'로만(12/08 LSY:
    # 신고서·성적서가 라벨보다 우선, 라벨 판독 오타·표기 차이로 문제처럼 보이던 것)
    ref = out["note"] and out.get("label_side_only") and _material_backed(row)
    row.set_note(TAG_SOURCE_REVIEW, None if ref else out["note"])
    row.set_note(TAG_REF_SOURCE_REVIEW, out["note"] if ref else None)
    return out


TAG_REF_LABEL = "참고(라벨 재질)"
TAG_REF_SOURCE_REVIEW = "참고(자료 확인)"


def _material_backed(row: HistoryRow) -> bool:
    """재질 칸이 담당자 확정 값이거나 수입신고서·시험성적서 근거로 정해졌는지."""
    cell = row.cells.get(C_MATERIAL)
    if not cell or not cell.value:
        return False
    return cell.final_value is not None or any(
        e.source in ("IMPORT_DECL", "TEST_REPORT") for e in cell.evidence
    )


def _label_check(row: HistoryRow, ctx: JudgeContext) -> None:
    """라벨 재질이 지금 재질 칸과 다르면 비고 한 줄(값은 안 바꿈, material/label_diff.py)."""
    terms = label_terms_from(ctx.docs_for(row))
    if not terms and row.model:
        # 탭 4 [라벨 읽기]로 저장해 둔 라벨 재질(label_read/store.py, 재질 관련 값만)
        from app.a3_judge.label_read.material_map import split_label_materials, tidy
        from app.a3_judge.label_read.store import load

        saved = load(row.shipper_id, row.model)
        if saved and saved.terms:
            # 라벨 읽기에서 맞춘 코드명을 쓴다(모달 표와 비고 경고가 같은 말을 하게, 12/01 시험에서 발견)
            from app.a3_judge.ai_material.learn import apply_memory

            mem_terms = apply_memory(
                row.shipper_id, saved.terms
            )  # 담당자가 저장해 둔 값도 반영(12/01)
            terms = [str(t.get("code_name") or t.get("raw") or "") for t in mem_terms]
            terms = [t for t in terms if t]
        elif saved and saved.material_text:
            terms = [tidy(t) for t in split_label_materials(saved.material_text)]
    msg = label_warning(
        material_list(row.text(C_MATERIAL)), terms, ctx.aliases, ctx.known_materials
    )
    ref = bool(msg) and _material_backed(row)
    row.set_note(TAG_LABEL, None if ref else msg)
    row.set_note(TAG_REF_LABEL, msg if ref else None)


def _record_from_history(row: HistoryRow, past: HistoryRow | None, ctx: JudgeContext) -> None:
    raw = past.text(C_RECORD) if past else ""
    no, approved = parse_record_cell(raw)
    if not no:
        row.set_ai(C_RECORD, None, flag="need_check", memo="등록된 실적·이력 없음")
        row.set_note(TAG_RECORD, no_record.NO_DATA)
        return
    if approved and is_expired(approved, ctx.today):
        exp = expires_on(approved).strftime("%Y.%m.%d")
        row.set_ai(C_RECORD, None, flag="need_check", memo=f"실적 만료 ({no}, {exp})")
        row.set_note(TAG_RECORD, no_record.expired(no, exp))
        return
    e = ev("HISTORY", past.row_id, f"이력 {past.text(C_BL)} 실적 (유효)")  # type: ignore[union-attr]
    row.set_ai(C_RECORD, raw, [e])
    row.set_note(TAG_RECORD, None)


MAKER_BASIS = {"HISTORY": "이력", "IMPORT_DECL": "이전 수입신고서", "MANUAL": "담당자 입력"}


def _maker_basis(row: HistoryRow, address: str) -> str:
    """실적 카드 '공장' 판정이 무엇을 기준으로 했는지(화면 표시용, 11/30 LSY 요청).
    공장은 제조사 칸의 업소 코드로 맞춘다. 서류 주소가 없으면 그 코드는 이력·이전 신고에서 온 것."""
    cell = row.cells.get(C_MAKER)
    if cell and cell.final_value is not None:
        return MAKER_BASIS["MANUAL"]
    srcs = [e.source for e in (cell.evidence if cell else [])]
    if address and not any(s in ("HISTORY", "IMPORT_DECL") for s in srcs):
        return "서류 주소"
    for s in srcs:
        if s in MAKER_BASIS:
            return MAKER_BASIS[s]
    return "서류 주소" if address else "확인 필요"


TAG_FACTORY_CASES = "공장별 실적"


def _factory_cases(row: HistoryRow, ctx: JudgeContext, maker: dict) -> list[str]:
    """제조사가 확정되지 않았을 때(후보 2곳 이상, 담당자 값 없음) 공장마다 실적 결론을 나눠 보인다(12/04 LSY).
    규칙만 쓴다(AI 없음). 값은 바꾸지 않고 비고·근거 패널에만."""
    cell = row.cells.get(C_MAKER)
    if not ctx.records or (cell and cell.final_value) or not (cell and cell.flag == "need_check"):
        return []
    cands = [c for c in maker.get("candidates", []) if c.get("code")][:3]
    if len(cands) < 2:
        return []
    out = []
    for c in cands:
        choice = choose_record(
            _records_with_spec(ctx.records, row.text(C_SPEC), ctx),
            material_list(row.text(C_MATERIAL)),
            c["code"],
            c.get("address", ""),
            row.text(C_NAME_KO),
            ctx.today,
            spec=row.text(C_SPEC),
            same_spec=engine.record_spec_match_of(ctx.settings),
            color=row.text(COLOR_COLUMN),
            color_check=bool(ctx.rule("color_check", False)),
            outer_color=row.text(OUTER_COLOR_COLUMN),
        )
        if choice.value:
            out.append(f"공장이 {c['code']}면 실적 {choice.value} 사용 가능")
        else:
            out.append(f"공장이 {c['code']}면 유효 실적 없음 → 정밀검사 대상")
    return out


def _records_with_spec(records: list, row_spec: str, ctx: JudgeContext | None = None) -> list:
    """실적 재질 구분 칸이 비었으면 채운 사본으로 비교한다(저장하지 않음, 12/09 LSY).
    계산은 탭 2 실적 표와 같은 spec_class/record_spec(성적서 우선: 설정 고정 → 성적서 깊이 글자 → 성적서 숫자
    → 시험 단위 → 실적DB 규격 구분). 검체마다 구분이 다르면 이 행 구분과 같은 것이 있을 때 그것, 없으면
    ' / '로 이어 붙인다(다름으로 비교됨)."""
    if not row_spec:
        return records
    from app.a3_judge.spec_class.parse import same_spec
    from app.a3_judge.spec_class.record_spec import sample_spec_info

    settings = ctx.settings if ctx else None
    law = _law_or_rule_table(ctx) if ctx else None  # 성적서 숫자 → 공전 표(record_spec 3단계)
    out = []
    for r in records:
        if r.spec_class or not r.sample_parts:
            out.append(r)
            continue
        infos = [sample_spec_info(r, sp, settings, "", law) for sp in r.sample_parts]
        specs = list(dict.fromkeys(i.value for i in infos if i.value))
        hit = next((x for x in specs if same_spec(x, row_spec)), "")
        if not hit:
            # 성적서 깊이 글자와 숫자가 다르고 숫자 쪽이 이 행과 같으면 인정(비고에만 적음, 12/09 LSY)
            hit = next(
                (i.numbers for i in infos if i.numbers and same_spec(i.numbers, row_spec)), ""
            )
        out.append(r.model_copy(update={"spec_class": hit or " / ".join(specs)}) if specs else r)
    return out


def _spec_text_number_note(rec, ctx: JudgeContext) -> str:
    """고른 실적 성적서의 깊이 글자와 숫자가 다르면 비고 한 줄(확인 필요 아님, 12/09 LSY)."""
    from app.a3_judge.spec_class.record_spec import sample_spec_info

    law = _law_or_rule_table(ctx)
    for sp in rec.sample_parts:
        i = sample_spec_info(rec, sp, ctx.settings, "", law)
        if i.source == "깊이 글자" and i.numbers and "성적서 숫자로는" in i.note:
            return f"실적 {rec.record_no} 성적서 깊이 글자 {i.value} · 숫자로는 {i.numbers}"
    return ""


FOLDER_RECORD_NOTE = "드라이브 모델 폴더의 '정밀 실적' 폴더로 연결 — 공장·재질 확인 필요"


def _folder_record(row: HistoryRow, ctx: JudgeContext) -> tuple[str, str] | None:
    """규칙(공장·재질)으로 못 고를 때: 유효 실적 중 탭 2 '사용 모델'(드라이브 모델 폴더 이름)에 이 행 모델이 든 것이
    하나뿐이면 그 실적(12/04 LSY: 폴더가 있는데 실적번호를 못 끌고 옴). 여러 개면 고르지 않는다."""
    mk = name_key(row.model or "")
    if not mk:
        return None
    hits = [
        r.record_no
        for r in ctx.records
        if getattr(r, "status", "") != "만료" and mk in {name_key(m) for m in r.products}
    ]
    return (hits[0], FOLDER_RECORD_NOTE) if len(hits) == 1 else None


SET_RECORD_NOTE = "세트: 재질 구분마다 실적 — 한 행 안에서 줄을 나눠 적음"


def _set_records(
    row: HistoryRow, ctx: JudgeContext, mats: list[str], code: str, address: str, name_ko: str
) -> bool:
    """재질 구분이 여러 개(' / ')인 세트 행(12/10 SAMC 답): 행을 나누지 않고 실적접수번호 칸 안에서
    구분마다 한 줄씩 '구분: 실적번호 (승인일)'로 맞춘다. 한 실적이 모두 덮으면 여기서 하지 않는다(보통 고르기).
    구분 하나라도 실적을 못 찾으면 False(보통 고르기로 → 확인 필요)."""
    conds = [c.strip() for c in row.text(C_SPEC).split(" / ") if c.strip()]
    if len(conds) < 2:
        return False
    picks = []
    for c in conds:
        ch = choose_record(
            _records_with_spec(ctx.records, c, ctx),
            mats,
            code,
            address,
            name_ko,
            ctx.today,
            spec=c,
            same_spec=engine.record_spec_match_of(ctx.settings),
            color=row.text(COLOR_COLUMN),
            color_check=bool(ctx.rule("color_check", False)),
            outer_color=row.text(OUTER_COLOR_COLUMN),
        )
        if not ch.value:
            return False
        picks.append((c, ch))
    if len({ch.record_no for _, ch in picks}) < 2:
        return False
    lines = [f"{c}: {ch.value}" for c, ch in picks]
    evs = [
        Evidence(source="RULE", ref=ch.record_no, note=f"{c} → 정밀검사 면제: {ch.note}")
        for c, ch in picks
    ]
    row.set_ai(C_RECORD, "\n".join(lines), evs, flag="need_check", memo=SET_RECORD_NOTE)
    warns = []
    for _, ch in picks:
        rec = next(r for r in ctx.records if r.record_no == ch.record_no)
        if w := expiry_warning(rec, ctx.today, ctx.warn_days):
            warns.append(w)
    row.set_note(TAG_RECORD, " / ".join(warns) or None)
    return True


def _record(row: HistoryRow, past: HistoryRow | None, ctx: JudgeContext, address: str) -> dict:
    detail: dict = {"candidates": [], "basis_date": ctx.today.isoformat()}
    if not ctx.records:
        _record_from_history(row, past, ctx)
        return detail
    _, code = split_maker(row.text(C_MAKER))
    if not code:  # 선적서류 수입신고서 등록번호(12/04, 품목코드 표에 붙은 값)
        code = str(
            ctx.item_codes.get(re.sub(r"\s", "", row.model or ""), {}).get("factory_code") or ""
        )
    detail["factory"] = {"code": code, "basis": _maker_basis(row, address)}
    mats = material_list(row.text(C_MATERIAL))
    name_ko = row.text(C_NAME_KO)
    own = _own_record(row, ctx, mats, code)
    if own:
        no, note = own
        rec = next(r for r in ctx.records if r.record_no == no)
        day = str(rec.approved_on or "")[:10].replace("-", ".")
        row.set_ai(
            C_RECORD, f"{no} ({day})" if day else no, [Evidence(source="RULE", ref=no, note=note)]
        )
        row.set_note(TAG_RECORD, expiry_warning(rec, ctx.today, ctx.warn_days) or None)
        return detail
    if _set_records(row, ctx, mats, code, address, name_ko):
        return detail
    choice = choose_record(
        _records_with_spec(ctx.records, row.text(C_SPEC), ctx),
        mats,
        code,
        address,
        name_ko,
        ctx.today,
        spec=row.text(C_SPEC),
        same_spec=engine.record_spec_match_of(ctx.settings),
        color=row.text(COLOR_COLUMN),
        color_check=bool(ctx.rule("color_check", False)),
        outer_color=row.text(OUTER_COLOR_COLUMN),
    )
    detail["candidates"] = choice.candidates
    if not choice.value and choice.precise_needed and ctx.rule("split_record_by_part", False):
        # 부품별 실적 분리(로직 점검 반영 11/25): 본체 + 뚜껑 등 부품 실적으로 재질을 모두 덮으면 그것을 쓴다
        split = choose_split(ctx.records, mats, code, address, name_ko, ctx.today)
        if split:
            split.candidates = choice.candidates
            choice = split
    if choice.value:
        rec = next(r for r in ctx.records if r.record_no == choice.record_no)
        row.set_note(
            TAG_SPEC_TEXT_NUMBER, None
        )  # 비고 대신 근거 '참고'로(12/09 LSY) — 예전 비고 지움
        e = Evidence(source="RULE", ref=choice.record_no, note=f"정밀검사 면제: {choice.note}")
        evs = [e]
        if ref := _spec_text_number_note(rec, ctx):
            evs.append(Evidence(source="TEST_REPORT", ref=choice.record_no, note=f"참고: {ref}"))
        row.set_ai(
            C_RECORD,
            choice.value,
            evs,
            flag="need_check" if choice.need_check else "ok",
            memo=choice.note if choice.need_check else "",
        )
        warn = expiry_warning(rec, ctx.today, ctx.warn_days)
        row.set_note(TAG_RECORD, warn or None)
        return detail
    if past and not choice.precise_needed:
        _record_from_history(row, past, ctx)
        return detail
    linked = _folder_record(row, ctx)
    if linked:
        no, note = linked
        rec = next(r for r in ctx.records if r.record_no == no)
        day = str(rec.approved_on or "")[:10].replace("-", ".")
        row.set_ai(
            C_RECORD,
            f"{no} ({day})" if day else no,
            [Evidence(source="RULE", ref=no, note=note)],
            flag="need_check",
            memo=f"{note} (규칙 고르기: {choice.note})",
        )
        row.set_note(TAG_RECORD, expiry_warning(rec, ctx.today, ctx.warn_days) or None)
        return detail
    note = choice.note
    # 폴더로 이어진 실적이 만료라 못 쓴 것이면 그렇게 알린다(12/04 LSY: 왜 안 뜨는지 보이게)
    mk = name_key(row.model or "")
    gone = [
        c
        for c in choice.candidates
        if c.get("expired")
        and mk
        and any(
            r.record_no == c["record_no"] and mk in {name_key(m) for m in r.products}
            for r in ctx.records
        )
    ]
    if gone:
        last = max(gone, key=lambda c: c.get("approved_on") or "")
        end = str(last.get("expires_on") or "확인 필요").replace("-", ".")
        note = f"실적 {last['record_no']}은(는) {end} 만료 → 이 번호로 신고 불가, 정밀검사 필요"
        # 번호는 보이게 칸에 넣되 확인 필요로(12/04 LSY 요청). 비고 ⚠️로 만료를 알린다
        row.set_ai(
            C_RECORD,
            last.get("value") or last["record_no"],
            [Evidence(source="RULE", ref=last["record_no"], note=f"{FOLDER_RECORD_NOTE} · {note}")],
            flag="need_check",
            memo=note,
        )
        row.set_note(TAG_RECORD, note)
        return detail
    row.set_ai(
        C_RECORD,
        None,
        [Evidence(source="RULE", ref="record_pick", note=note)],
        flag="need_check",
        memo=note,
    )
    row.set_note(TAG_RECORD, note)
    return detail


def _law_check_record(row: HistoryRow, ctx: JudgeContext) -> None:
    """실적 칸에 든 실적의 성적서 시험 결과를 공전과 대조해 근거 한 줄로 붙인다(12/09 LSY).
    값은 바꾸지 않는다. 부적합 의심·성적서 기준≠공전이면 칸을 확인 필요로(사람 값이 없을 때만)."""
    from app.a3_judge.law_check.compare import Sample, check
    from app.a3_judge.spec_class.judge_report import parse_tag, parse_verdicts

    cell = row.cells.get(C_RECORD)
    if not cell:
        return
    nos = [
        n
        for part in re.split(r"[,/\n]", row.text(C_RECORD) or "")
        if (n := parse_record_cell(part)[0])
    ]
    table = _law_or_rule_table(ctx) or {}
    for no in nos:
        rec = next((r for r in ctx.records if r.record_no == no), None)
        samples = []
        for sp in rec.sample_parts if rec else []:
            unit, limits, results = parse_tag(sp.part)
            samples.append(
                Sample(
                    material=sp.material or "",
                    unit=unit,
                    limits=limits,
                    results=results,
                    verdicts=parse_verdicts(sp.part),
                )
            )
        got = check(samples, table, no if len(nos) > 1 else "")
        if not got.outcome:
            continue
        cell.evidence.append(Evidence(source="TEST_REPORT", ref=no, note=got.note))
        if got.flag and cell.final_value is None and cell.flag == "ok":
            cell.flag, cell.memo = "need_check", got.note


def _edited(row: HistoryRow, col: str) -> bool:
    cell = row.cells.get(col)
    return bool(cell and cell.final_value)


def _rule_check(row: HistoryRow, ctx: JudgeContext, address: str) -> None:
    """담당자가 직접 고친 재질·실적이 규칙에 맞는지 — 값은 바꾸지 않고 비고에만 표시(RULES 11-9)."""
    mat_problems = (
        check_material(row.text(C_MATERIAL), ctx.known_materials)
        if _edited(row, C_MATERIAL)
        else []
    )
    row.set_note(TAG_MATERIAL_RULE, " / ".join(mat_problems) or None)
    rec_problems: list[str] = []
    if _edited(row, C_RECORD):
        _, code = split_maker(row.text(C_MAKER))
        rec_problems = check_record(
            row.text(C_RECORD),
            material_list(row.text(C_MATERIAL)),
            code,
            address,
            row.text(C_NAME_KO),
            ctx.records,
            ctx.today,
        )
    row.set_note(TAG_RECORD_RULE, " / ".join(rec_problems) or None)


def _photo_key(name: str) -> str:
    """사진 폴더 이름 비교용: '+'는 띄어쓰기, 끝 '(3)' 같은 번호·한글 설명은 빼고 영문·숫자만."""
    n = (name or "").replace("+", " ")
    n = re.sub(r"\(\s*\d+\s*\)\s*$", "", n)
    n = re.sub(r"[\d.]*\s*[가-힣]+.*$", "", n)
    return name_key(n)


def _photo_by_name(name_en: str, folders: set[str]) -> bool:
    """영문 제품명이 사진 폴더 이름과 같거나 한쪽이 다른 쪽을 품으면(6글자 이상) 사진 있음(12/04 LSY)."""
    key = _photo_key(name_en)
    if len(key) < 6:
        return False
    for f in folders:
        fk = _photo_key(f)
        if len(fk) >= 6 and (fk == key or fk in key or key in fk):
            return True
    return False


def _photo_check(row: HistoryRow, ctx: JudgeContext) -> None:
    """화주 설정의 현품 사진 받는 방식·색상 사진 필수 제품 → 비고 안내(rule_check/photo_rule.py, 12/03)."""
    got = check_photo(
        mode=str(ctx.rule("photo_submission_mode", "") or ""),
        # 이번 서류의 사진·라벨, 또는 드라이브 '현품 사진 및 라벨' 모델 폴더의 사진(12/04 LSY: 보통 거기 둔다)
        has_photo=any(d.doc_type in PHOTO_TYPES for d in ctx.docs_for(row))
        or bool(row.model and row.model.strip().upper() in ctx.photo_models)
        # B사 드라이브 사진 폴더는 실적번호별(12/04 LSY)
        or any(no.upper() in ctx.photo_models for no in _row_record_nos(row, ctx))
        # B사 사진 폴더 이름 = 영문 제품명('STONEWARE+(PALM+BOWL)+2.5미만', 'WOOD TRAY (3)')
        or _photo_by_name(row.text(C_NAME_EN), ctx.photo_models),
        color_required=bool(ctx.rule("photo_color_required", False)),
        color_products=str(ctx.rule("photo_color_products", "") or ""),
        model=row.model,
        name_ko=row.text(C_NAME_KO),
        name_en=row.text(C_NAME_EN),
    )
    row.set_note(TAG_PHOTO, got["사진"])
    row.set_note(TAG_COLOR_PHOTO, got["색상 사진"])


def judge_row_detail(row: HistoryRow, ctx: JudgeContext) -> tuple[HistoryRow, dict]:
    if row.locked:
        return row, {"locked": True}
    row = row.model_copy(deep=True)
    # 담당자가 신고 모델을 바꿨으면 그 모델로 판단(spare_parts/model_change.py)
    row.set_note(TAG_MODEL_CHANGE, apply_model_change(row))

    past = find_past(ctx.history, row.model, row.is_part, row.row_id)
    unmodeled_note: str | None = None
    if not row.model:
        # 모델 코드가 없는 행: 영문명이 같은 이력으로(약한 근거라 확인 필요, material/unmodeled.py)
        past, unmodeled_note = find_by_name(
            ctx.history, row.text(C_NAME_EN), row.is_part, row.row_id
        )
    row.set_note(TAG_UNMODELED, unmodeled_note or None)
    from_main = False
    if row.is_part and ctx.rule("spare_same_as_model", False):
        # 부분품은 본품과 같은 재질·실적으로 신고(spare_same_as_model)
        main = find_past(ctx.history, row.model, False, row.row_id)
        if main:
            from_main = past is None
            past = past or main
    # 부분품 행: spare_same_as_model이면 본품(같은 모델) 수입신고서를 그대로 쓰고,
    # 아니면 부분품 자체 모델의 신고서만 본다(합친 부분품 행은 모델이 본품과 같아 쓰지 않음)
    spare_same = bool(ctx.rule("spare_same_as_model", False))
    use_product = bool(row.model) and (not row.is_part or spare_same or not row.part_lines)
    product = product_for(row, ctx) if use_product else None

    _names(row, past, from_main, product, ctx.item_codes.get(re.sub(r"\s", "", row.model or "")))
    _en_from_same_ko(row, ctx.history)
    _part_guess_note(row, ctx.history)
    _mark_part_names(row)

    order = list(ctx.rule("material_source_order", []) or []) or None  # type: ignore[call-overload]
    m = resolve_material(
        row.model,
        past,
        ctx.aliases,
        product=product,
        records=ctx.records,
        docs=ctx.docs_for(row),
        order=order,
        known=ctx.known_materials,
    )
    if from_main:
        for e in m.evidence:
            e.note += " — 부분품은 본품과 같은 재질(spare_same_as_model)"
    if not row.model and past and m.flag == "ok":
        m.flag, m.memo = "need_check", "모델 코드 없음: 영문명으로 찾은 이력 — 확인 필요"
    typo = ", ".join(f"{a} → {b}" for a, b in m.typo_fixes.items())
    if typo:  # 비고 대신 근거 '참고'로(12/09 LSY)
        m.evidence.append(
            Evidence(source="RULE", ref="material_typo", note=f"참고: 자료 재질 오타 맞춤: {typo}")
        )
    row.set_ai(C_MATERIAL, m.value, m.evidence, flag=m.flag, memo=m.memo)
    row.set_note(TAG_MATERIAL_TYPO, None)  # 예전 비고 지움

    _spec_report_first(row, ctx, past)  # 재질 구분만 성적서 → 같은 모델 이력 순서(HS 요청 12/08)
    maker_detail = _maker(row, past, ctx, product)
    record_detail = _record(row, past, ctx, maker_detail.get("address", ""))
    _law_check_record(row, ctx)  # 고른 실적의 성적서 ↔ 공전 대조(12/09 LSY, 근거 한 줄)
    _color_from_report(row, ctx)  # 실적을 고른 뒤: 색상 칸이 비면 성적서 검체 색(B사)
    _spec_from_override(row, ctx)  # ① 기업 설정 실적별 재질 구분 고정(최우선, 담당자 값 다음)
    _spec_from_same_record(row, ctx)  # 실적을 고른 뒤: 같은 실적 = 같은 재질 구분(A기업 특이사항)
    _rule_check(row, ctx, maker_detail.get("address", ""))
    _label_check(row, ctx)
    review = _source_review(row, product, ctx)
    cases = _factory_cases(row, ctx, maker_detail)
    row.set_note(TAG_FACTORY_CASES, " / ".join(cases) or None)
    _photo_check(row, ctx)
    no_source = (
        product is None
        and past is None
        and not _row_record_nos(row, ctx)
        and not row.text(C_RECORD)
    )
    row.set_note(TAG_NO_SOURCE, NO_SOURCE_NOTE if no_source else None)
    row.refresh_status()
    detail = {
        "material": {
            "candidates": m.candidates,
            "evidence": [e.model_dump() for e in m.evidence],
            # 실제로 쓴 근거 순서(화주 설정 material_source_order) — 화면 재질 카드 4개를 이 순서로 보인다
            "order": order or list(DEFAULT_ORDER),
        },
        "maker": maker_detail,
        "record": record_detail,
        "past_row_id": past.row_id if past else None,
        # 📎 자료 확인(수입신고서·라벨 재질 나란히 + 다른 점), 12/04 LSY 요청
        "source_review": review["lines"],
        "factory_cases": cases,  # 제조사 미확정일 때 공장별 실적 결론(12/04)
    }
    return row, detail


def judge_row(row: HistoryRow, ctx: JudgeContext) -> HistoryRow:
    return judge_row_detail(row, ctx)[0]


__all__ = ["judge_row", "judge_row_detail", "to_date"]
