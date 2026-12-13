"""화주 설정(ShipperSettings) — A4 소유. 키 목록은 RULES 11-11. 담당: KHS(모델)"""

from pydantic import BaseModel, ConfigDict
from pydantic import Field as PField


class ShipperSettings(BaseModel):
    model_config = ConfigDict(extra="allow")  # 새 규칙 키는 JUJ가 rules/*.json에 추가

    shipper_id: str  # 가명 id (예: A, B). 실명 금지
    display_name: str  # 예: A사(가전)
    required_docs: list[str] = PField(default_factory=list)
    merge_spare_parts: bool = False
    color_check: bool = False
    max_rows_per_declaration: int | None = None
    sort_by: list[str] = PField(default_factory=list)
    # A3 판단·신고건 나누기 스위치(LSY 요청, 12/04 정식 등록). 기본값 = rules/default.json과 같다. RULES 11-11
    prefer_past_factory_code: bool = (
        False  # 제조업소 코드: 이전 신고 코드를 먼저(A사 예외, 확인 필요 8)
    )
    spare_same_as_model: bool = False  # 부속품만 신고 → 본품 실적 사용
    # 신고건 키 4개는 모두 끌 수 있다(HS 요청 12/07, JUJ PR #62). 끄면 그 조건으로 나누지 않는다 — RULES 11-6
    group_by_vessel: bool = True  # 신고건 키에 모선(화물관리번호 앞 11자리)
    group_by_maker: bool = True  # 신고건 키에 제조업소 코드
    group_by_color: bool = False  # 신고건 키에 색상(B사)
    one_record_per_declaration: bool = True  # 신고건당 실적 1개(끄면 여러 개, B사)
    same_record_same_spec: bool = True  # 실적은 재질 구분이 같은 것만(A·B사 값 확인 필요)
