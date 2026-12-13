"""수입신고서·시험성적서 판독 값과 등록 후보. 담당: KHS(12/04까지 YHS)

판독 값 형식은 기존 도구 수입신고서.json / test_reports/<번호>.json과 같다(키 이름 유지).
"""

from typing import Literal, get_origin

from pydantic import BaseModel, model_validator
from pydantic import Field as PField


class _NullToEmpty(BaseModel):
    """기존 도구 JSON은 빈 칸을 null로 둔다. 글자 칸(str)의 null은 ""로 받는다(12/04, null이면 등록 전체가 멈추던 문제)."""

    @model_validator(mode="before")
    @classmethod
    def _none_to_empty(cls, data: object) -> object:
        if not isinstance(data, dict):
            return data
        out = dict(data)
        for name, f in cls.model_fields.items():
            if out.get(name, "") is None and f.annotation is str:
                out[name] = ""
            elif out.get(name, "") is None and get_origin(f.annotation) is list:
                out[name] = []
        return out


class DeclMaterial(_NullToEmpty):
    code: str = ""  # 14자리 재질 코드
    name: str = ""  # 재질 코드명


class ImportDecl(_NullToEmpty):
    receipt_no: str = ""
    receipt_date: str | None = None
    accepted_date: str | None = None  # 신고수리일
    inspection_type: str | None = None  # 정밀 · 서류 · 현장 …
    product_en: str | None = None
    product_ko: str | None = None
    materials: list[DeclMaterial] = PField(default_factory=list)
    maker_code: str | None = None
    maker_name: str | None = None
    maker_address: str | None = None


class TestSample(_NullToEmpty):
    material: str = ""
    part: str = ""
    color: str = ""
    remark: str = ""
    unit: str = ""  # 이 검체 시험 항목(납·카드뮴)의 기준 단위(예: µg/cm2) — tests에서 채움(12/07)


class TestItem(_NullToEmpty):
    """성적서 시험 결과 한 줄(납·카드뮴 등). 단위로 재질 구분(깊이)을 짐작한다(12/07 LSY)."""

    item: str = ""  # 납·카드뮴
    unit: str = ""  # µg/cm2 · mg/L
    limit: str = ""  # 8 이하
    result: str = ""
    verdict: str = ""  # 적합
    remark: str = ""  # 무착색유리제(가열조리용) 검체(1)/바스켓 전면


class TestReport(_NullToEmpty):
    receipt_no: str = ""  # = 실적접수번호
    samples: list[TestSample] = PField(default_factory=list)
    tests: list[TestItem] = PField(default_factory=list)
    approval_date: str | None = None
    applied_date: str | None = None
    maker_code: str | None = None
    maker_name: str | None = None
    models: list[str] = PField(default_factory=list)


class Candidate(BaseModel):
    """등록 후보 1줄(DESIGN 6장 '등록 후보' 표). 칸마다 상태: ok · need_check · different(기존 등록과 다름)."""

    cand_id: str
    kind: Literal["수입신고서", "시험성적서"]
    filename: str
    doc_id: str = ""  # 저장한 원본(로컬 사본) id
    receipt_no: str = ""
    model: str = ""
    product_ko: str = ""
    product_en: str = ""
    materials: list[str] = PField(default_factory=list)
    material_codes: list[str] = PField(default_factory=list)
    maker_code: str = ""
    maker_name: str = ""
    maker_address: str = ""
    inspection_type: str = ""  # 정밀 · 서류
    applied_on: str = ""
    approved_on: str = ""
    sample_parts: list[TestSample] = PField(default_factory=list)
    status: dict[str, str] = PField(default_factory=dict)  # 칸 이름 → ok|need_check|different
    previous: dict[str, str] = PField(default_factory=dict)  # 기존 등록 값(다를 때만)
    warnings: list[str] = PField(default_factory=list)
    parser: Literal["json", "llm", "none"] = "json"
    folder: str = ""  # 드라이브 폴더 id(같은 폴더 수입신고서로 빈 접수번호 채우기, 12/04)
    folder_name: str = ""  # 드라이브 폴더 이름(A사: 모델명 폴더 → 탭 4 모델 연결, 12/04)
