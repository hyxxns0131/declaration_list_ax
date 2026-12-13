"""라벨 표기 → 재질 코드명 '기억'(추천만). 담당: LSY [신규] A3-7 (12/01 LSY 결정: 학습이 아니라 기억·추천만)

- 담당자가 라벨 창에서 못 맞춘 표기에 재질 코드명을 고르면 화주별로 기억한다(DATA_DIR/label_memory/{화주}.json, PC 안).
- 다음에 같은 표기가 나오면 '전에 고른 값' 후보로 먼저 보여 준다. 재질 칸에는 자동으로 넣지 않는다(확정은 담당자).
- 화주명·원본 글자는 저장하지 않는다(표기 낱말과 코드명만). 지우기(forget) 가능.
"""

import json
import re
from datetime import datetime

from app.core.config import get_settings


def _safe(text: str) -> str:
    return re.sub(r"[^0-9A-Za-z가-힣._-]", "_", text or "")[:40] or "_"


def _key(term: str) -> str:
    return re.sub(r"\s+", "", term or "").lower()


def _path(shipper_id: str):
    return get_settings().data_path / "label_memory" / f"{_safe(shipper_id)}.json"


def _load(shipper_id: str) -> dict:
    try:
        return json.loads(_path(shipper_id).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _save(shipper_id: str, data: dict) -> None:
    p = _path(shipper_id)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def recall(shipper_id: str, term: str) -> str:
    """전에 고른 코드명(없으면 빈 글자)."""
    return str((_load(shipper_id).get(_key(term)) or {}).get("code_name", ""))


def remember(shipper_id: str, term: str, code_name: str) -> None:
    data = _load(shipper_id)
    data[_key(term)] = {
        "term": term.strip(),
        "code_name": code_name,
        "at": datetime.now().isoformat(timespec="seconds"),
    }
    _save(shipper_id, data)


def forget(shipper_id: str, term: str) -> bool:
    data = _load(shipper_id)
    if data.pop(_key(term), None) is None:
        return False
    _save(shipper_id, data)
    return True


def memory_list(shipper_id: str) -> list[dict]:
    return sorted(_load(shipper_id).values(), key=lambda x: x.get("term", ""))


def apply_memory(shipper_id: str, terms: list[dict]) -> list[dict]:
    """라벨 표의 못 맞춘 표기에 '전에 고른 값'을 채워 보여 준다(화면·경고용, 저장 파일은 안 바꿈).
    12/01 LSY: 비슷한 표기는 담당자가 고쳐 둘 수 있어야 함 → 한 번 저장하면 다음부터 맞춘 것으로 보임."""
    data = _load(shipper_id)
    out = []
    for t in terms:
        t = dict(t)
        hit = data.get(_key(str(t.get("raw", ""))))
        if hit and hit.get("code_name"):  # 담당자가 저장해 둔 값이 프로그램이 맞춘 값보다 먼저
            t["code_name"] = hit["code_name"]
            t["how"] = "전에 고른 값(담당자)"
        out.append(t)
    return out
