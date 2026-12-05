"""행(모델) ↔ 등록된 수입신고서 연결 — 이름으로 못 찾을 때 담당자가 한 번 고르면 기억. 담당: LSY [신규] (12/04 B사)

B사는 검역이력 모델이 숫자 품목코드라 등록 자료(탭 2)와 이름으로도 못 맞는 행이 있다.
담당자가 [근거] 창에서 수입신고서를 고르면 {화주: {모델(대문자): 신고서 키}}로 DATA_DIR/judge_product_links.json에 둔다.
같은 모델의 다른 행·다음 선적도 이 연결을 쓴다. 파일은 PC 안(git 제외).
"""

import json

from app.a2_registry.products.service import products_for
from app.core.config import get_settings


def product_key(p: dict) -> str:
    """신고서 키: 접수번호가 있으면 그것, 없으면 모델·영문 품명(대문자)."""
    return str(p.get("receipt_no") or p.get("model") or p.get("product_en") or "").strip().upper()


def _path():
    return get_settings().data_path / "judge_product_links.json"


def load_links(shipper_id: str) -> dict[str, str]:
    try:
        data = json.loads(_path().read_text(encoding="utf-8")) if _path().exists() else {}
    except (OSError, ValueError):
        data = {}
    return dict(data.get(shipper_id) or {})


def save_link(shipper_id: str, model: str, key: str) -> dict[str, str]:
    """key가 비면 연결을 지운다."""
    p = _path()
    try:
        data = json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
    except (OSError, ValueError):
        data = {}
    links = dict(data.get(shipper_id) or {})
    m = model.strip().upper()
    if key:
        links[m] = key.strip().upper()
    else:
        links.pop(m, None)
    data[shipper_id] = links
    p.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    return links


def product_choices(shipper_id: str) -> list[dict]:
    """[근거] 창 목록: 신고서마다 한 줄(같은 키는 최근 것). 품명·한글명·재질·제조업소."""
    best: dict[str, dict] = {}
    for p in products_for(shipper_id):
        k = product_key(p)
        if k and (
            k not in best
            or str(p.get("receipt_date") or "") >= str(best[k].get("receipt_date") or "")
        ):
            best[k] = p
    out = [
        {
            "key": k,
            "name_en": str(p.get("product_en") or p.get("model") or ""),
            "name_ko": str(p.get("product_ko") or ""),
            "materials": [str(m) for m in p.get("materials") or []],
            "maker": str(p.get("maker_name") or ""),
            "maker_code": str(p.get("maker_code") or ""),
            "receipt_no": str(p.get("receipt_no") or ""),
            "receipt_date": str(p.get("receipt_date") or ""),
        }
        for k, p in best.items()
    ]
    return sorted(out, key=lambda x: x["name_en"].upper())
