"""재질 근거 카드 [자세히] — 근거 1건의 원래 값 보기(읽기만). 담당: LSY [신규] (11/30 LSY 요청)

source: HISTORY(과거 검역이력 행) · IMPORT_DECL(이전 수입신고서) · TEST_REPORT(시험성적서 실적)
돌려주는 것: {"ok", "title", "items": [{label, value}], "table": {"head": [...], "rows": [[...]]} | None}
판단·저장은 하지 않는다. 화주명은 이 자료에 없다(제조사·수출자는 가리지 않음, 매니저 요청 11/30).
"""

from app.a2_registry.products.service import products_for
from app.a2_registry.records.service import get_record
from app.core.errors import AppError
from app.core.schema.history import C_BL, C_MAKER, C_MATERIAL, C_RECORD, HistoryRow
from app.core.storage import work_db

NONE = {"ok": False, "reason": "자료를 찾지 못했습니다 (확인 필요)."}


def _items(pairs: list[tuple[str, str | None]]) -> list[dict]:
    return [{"label": k, "value": v or "-"} for k, v in pairs]


def history_detail(row: HistoryRow) -> dict:
    return {
        "ok": True,
        "title": f"과거 검역 이력 {row.text(C_BL)}",
        "items": _items(
            [
                ("B/L", row.text(C_BL)),
                ("모델", row.model),
                ("재질", row.text(C_MATERIAL)),
                ("실적접수번호(승인일)", row.text(C_RECORD)),
                ("제조사", row.text(C_MAKER)),
                ("승인번호", row.text("승인번호") or "미승인"),
            ]
        ),
        "table": None,
    }


def import_decl_detail(product: dict) -> dict:
    return {
        "ok": True,
        "title": f"이전 수입신고서 {product.get('receipt_no') or ''}",
        "items": _items(
            [
                ("접수번호", product.get("receipt_no")),
                ("접수일", product.get("receipt_date")),
                ("검사 종류", product.get("inspection_type")),
                ("모델", product.get("model")),
                ("한글 제품명", product.get("product_ko")),
                ("재질", ", ".join(product.get("materials") or [])),
                ("제조사", product.get("maker_name")),
                ("업소 코드", product.get("maker_code")),
            ]
        ),
        "table": None,
    }


def report_detail(rec) -> dict:
    return {
        "ok": True,
        "title": f"시험성적서 {rec.record_no}",
        "items": _items(
            [
                ("실적접수번호", rec.record_no),
                ("승인일", rec.approved_on),
                ("만료일", rec.expires_on),
                ("상태", rec.status),
                (
                    "제조사",
                    f"{rec.factory_name} ({rec.factory_code})"
                    if rec.factory_code
                    else rec.factory_name,
                ),
                ("실적 재질", ", ".join(rec.materials)),
                ("재질 구분", rec.spec_class),
                ("인정 모델", ", ".join(rec.products)),
            ]
        ),
        "table": {
            "head": ["검체 재질", "부위", "색상"],
            "rows": [[s.material or "-", s.part or "-", s.color or "-"] for s in rec.sample_parts],
        },
    }


def source_detail(row: HistoryRow, source: str, ref: str) -> dict:
    if source == "HISTORY":
        past = work_db.get_row(ref)
        return history_detail(past) if past else NONE
    if source == "IMPORT_DECL":
        hit = next(
            (
                p
                for p in products_for(row.shipper_id, row.model)
                if (p.get("receipt_no") or "") == ref
            ),
            None,
        )
        return import_decl_detail(hit) if hit else NONE
    if source == "TEST_REPORT":
        try:
            return report_detail(get_record(ref))
        except AppError:
            return NONE
    return {"ok": False, "reason": "이 근거는 자세히 보기가 없습니다."}
