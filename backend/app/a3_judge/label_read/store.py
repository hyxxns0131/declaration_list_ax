"""라벨 읽은 결과 저장 — 재질 관련 값만. 담당: LSY [신규] (11/30 LSY 결정)

저장하는 것(내 PC 로컬, DATA_DIR/label_reads/{화주}/{모델}.json, git 제외):
  모델, 모델 확인 여부, 라벨 재질 글자, 재질 코드명 맞춘 결과, 읽은 파일 이름(가린 것), 읽은 시각, 메모
저장하지 않는 것: 제조자·제조국·제품명 등 나머지 항목, 버린 화주 정보, OCR 전체 글자, 원본 파일·사진.
(제조자는 읽은 그 순간 화면에만 보인다 — 서류 제조사와 비교 표시용. 수출자와 다를 수 있음)
"""

import json
import re
from datetime import datetime
from pathlib import Path

from pydantic import BaseModel
from pydantic import Field as PField

from app.core.config import get_settings


class StoredLabel(BaseModel):
    model: str
    model_confirmed: bool = False
    # 실적번호 폴더(여러 모델 자료가 섞임) 라벨: 모델명이 안 적힌 게 보통 → 못 찾아도 경고 대신 참고(12/09)
    model_optional: bool = False
    material_text: str = ""  # 라벨 '재질' 칸 글자(가린 것)
    code_names: list[str] = PField(default_factory=list)  # 맞춘 재질 코드명
    unknown: list[str] = PField(default_factory=list)  # 못 맞춘 표기
    terms: list[dict] = PField(default_factory=list)  # [{raw, code_name, how}]
    source: str = ""  # 읽은 파일 이름(가린 것)
    read_at: str = ""
    notes: list[str] = PField(default_factory=list)


def _safe(text: str) -> str:
    return re.sub(r"[^0-9A-Za-z가-힣._-]", "_", text or "")[:80] or "_"


def _path(shipper_id: str, model: str) -> Path:
    return (
        get_settings().data_path
        / "label_reads"
        / _safe(shipper_id)
        / f"{_safe(model.upper())}.json"
    )


def save(shipper_id: str, item: StoredLabel) -> StoredLabel:
    item.read_at = item.read_at or datetime.now().isoformat(timespec="seconds")
    p = _path(shipper_id, item.model)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(item.model_dump_json(indent=2), encoding="utf-8")
    return item


def load(shipper_id: str, model: str) -> StoredLabel | None:
    if not model:
        return None
    p = _path(shipper_id, model)
    if not p.exists():
        return None
    try:
        return StoredLabel.model_validate(json.loads(p.read_text(encoding="utf-8")))
    except (OSError, ValueError):
        return None
