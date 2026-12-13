"""a3 판단 공개 함수(다른 영역은 이것만 부른다). DB·외부 API에서 판단 자료를 모은다. 담당: LSY

판단 함수(judge_row 등)는 JudgeContext만 받는 순수 함수이고, 여기서 자료를 준비한다.
"""

import re
from datetime import date

from app.a2_registry.drive_import.service import photo_models, photo_specs
from app.a2_registry.drive_import.shipping_decl import item_codes
from app.a2_registry.products.service import products_for
from app.a2_registry.records.service import valid_records
from app.a3_judge.factory.candidates import lookup
from app.a3_judge.material.codes import load_aliases, load_known_names
from app.a3_judge.pipeline.context import JudgeContext
from app.a3_judge.pipeline.judge_batch import judge_rows as _judge_rows
from app.a3_judge.pipeline.judge_row import judge_row_detail
from app.a3_judge.product_link.service import load_links
from app.a4_settings.engine.service import get_rules
from app.core.config import get_settings
from app.core.schema.document import ParsedDocument
from app.core.schema.history import HistoryRow
from app.core.schema.shipper import ShipperSettings
from app.core.storage import work_db


def build_context(
    shipper_id: str,
    history: list[HistoryRow],
    targets: list[HistoryRow],
    today: date | None = None,
    settings: ShipperSettings | None = None,
    extra_docs: list[ParsedDocument] | None = None,
) -> JudgeContext:
    s = get_settings()
    latest: dict[str, dict] = {}
    for p in products_for(shipper_id):
        # 모델 칸이 빈 신고서(B사 JSON)는 영문 품명으로 넣는다(12/04)
        m = (p.get("model") or p.get("product_en") or "").upper()
        if m and (
            m not in latest
            or (p.get("receipt_date") or "") >= (latest[m].get("receipt_date") or "")
        ):
            latest[m] = p
    # A사: 드라이브 모델 폴더 이름으로도 찾게(12/04 — JSON 모델 칸이 폴더 이름과 다른 신고서). 숫자뿐인 이름(B사
    # 실적번호 폴더)·이미 있는 모델은 건너뜀
    for p in products_for(shipper_id):
        f = str(p.get("folder_name") or "").strip().upper()
        if f and not re.fullmatch(r"[\d\s()-]+", f) and f not in latest:
            latest[f] = {**p, "_match_note": f"드라이브 모델 폴더 '{f}'의 수입신고서"}
    doc_ids = sorted({i for r in targets for i in r.source_doc_ids})
    docs = {d.doc_id: d for d in work_db.documents_by_ids(doc_ids)}
    docs.update({d.doc_id: d for d in extra_docs or []})
    return JudgeContext(
        settings=settings or get_rules(shipper_id),
        history=history,
        aliases=load_aliases(),
        known_materials=load_known_names(),
        records=valid_records(shipper_id, today),
        products=latest,
        product_links=load_links(shipper_id),
        item_codes=item_codes(shipper_id),
        photo_models=photo_models(shipper_id),
        photo_specs=photo_specs(shipper_id),
        docs=docs,
        factory_lookup=lookup,
        today=today or date.today(),
        addr_min_score=s.factory_addr_min_score,
        addr_min_gap=s.factory_addr_min_gap,
        warn_days=s.record_warn_days,
    )


def judge_rows(
    shipper_id: str,
    targets: list[HistoryRow],
    history: list[HistoryRow],
    today: date | None = None,
    settings: ShipperSettings | None = None,
    extra_docs: list[ParsedDocument] | None = None,
) -> list[HistoryRow]:
    """재질·제품명·제조사·실적을 채운 새 행 목록(저장은 호출한 쪽). extra_docs = 저장 안 한 서류(시험 실행)."""
    # 여러 화주 행이 섞여 오면(12/03, 여러 화주를 한 표에서 보기) 행마다 그 행의 shipper_id로 설정·이력·실적을 읽는다.
    # settings 인자(시험 실행)는 행이 모두 인자 화주일 때만 쓴다.
    owners = {r.shipper_id for r in targets if r.shipper_id}
    if len(owners) <= 1:
        sid = next(iter(owners), shipper_id) or shipper_id
        ctx = build_context(
            sid, history, targets, today, settings if sid == shipper_id else None, extra_docs
        )
        return _judge_rows(targets, ctx)
    done: dict[str, HistoryRow] = {}
    for sid in sorted(owners):
        part = [r for r in targets if r.shipper_id == sid]
        own_history = [h for h in history if h.shipper_id == sid]
        ctx = build_context(sid, own_history, part, today, None, extra_docs)
        done.update({r.row_id: r for r in _judge_rows(part, ctx)})  # 짝 행 포함
    out = [done.get(r.row_id, r) for r in targets]
    ids = {r.row_id for r in out}
    return out + [r for r in done.values() if r.row_id not in ids]  # 세트 짝 행(12/09)


def judge_detail(row: HistoryRow, history: list[HistoryRow]) -> dict:
    """화면 팝오버용: 한 행의 근거와 후보(저장하지 않는다)."""
    ctx = build_context(row.shipper_id, history, [row])
    _, detail = judge_row_detail(row, ctx)
    return detail
