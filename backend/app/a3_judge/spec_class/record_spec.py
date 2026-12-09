"""실적 성적서 검체 한 줄 → 재질 구분(규격 구분). 탭 2 실적 표와 판단(실적 고르기)이 같이 쓰는 단 하나의 계산.
담당: LSY [개선] (12/09: 탭 2·판단이 따로 계산해 같은 실적이 '이상'·'미만'으로 갈리던 것을 한 곳으로)

순서(성적서 우선, 12/09 LSY 결정):
  1) 기업 설정 '실적별 재질 구분 고정'(담당자가 정한 값)
  2) 성적서 깊이 글자('볼 *2.5cm이상') — 성적서에 직접 적힌 값
  3) 성적서 시험 기준 수치(납 8·카드뮴 0.7 µg/cm² 등) → 공전 표(spec_class/judge_report, 행 재질 구분과 같은 계산)
  4) 성적서 시험 단위만 → 공전 표
  5) 검역 이력 실적DB '규격 구분'(담당자 옛 기록) — 1~4가 모두 없을 때만
2와 3이 다르면 2를 쓰고 note에 '성적서 숫자로는 …'을(확인 필요 아님, 판단은 둘 중 행과 같은 쪽을 인정),, 5(실적DB)가 고른 값과 다르면 note에 '실적DB 기록: …'을 남긴다.
기록은 바꾸지 않는다(보여 주기만). 유리제·도자기제·법랑·옹기류 검체만(공전 총칙 3.자, 최신본 확인 필요).
"""

import re

from pydantic import BaseModel

from app.core.schema.record import Record, SamplePart

_UNIT_TAG = re.compile(r"\s*\[단위[^\]]*\]")


class SpecInfo(BaseModel):
    value: str = ""
    source: str = ""  # 설정 · 깊이 글자 · 성적서 숫자 · 시험 단위 · 실적DB
    note: str = ""  # 근거끼리 다를 때 한 줄(없으면 '')
    numbers: str = ""  # 성적서 숫자로 정한 값(깊이 글자와 다를 때 비교용, 12/09)


def _from_numbers(rec: Record, sp: SamplePart, table: dict | None) -> str:
    from app.a3_judge.spec_class.judge_report import OK, SampleTest, judge_sample, parse_tag

    unit, limits, results = parse_tag(sp.part)
    if not limits:
        return ""
    got = judge_sample(
        SampleTest(
            material=sp.material or (rec.materials[0] if rec.materials else ""),
            part=_UNIT_TAG.sub("", sp.part or "").strip(),
            unit=unit,
            limits=limits,
            results=results,
            record_no=rec.record_no,
        ),
        table,
    )
    return got.value if got.outcome == OK else ""


def _with_heat(v: str, material: str) -> str:
    if v and "가열조리용" in (material or "") and "가열조리용" not in v:
        return f"{v} / 가열조리용"
    return v


def sample_spec_info(
    rec: Record, sp: SamplePart, settings=None, model: str = "", table: dict | None = None
) -> SpecInfo:
    from app.a3_judge.pipeline.judge_row import spec_conditions, unit_conditions
    from app.a3_judge.spec_class.family import families_in
    from app.a3_judge.spec_class.parse import same_spec
    from app.a4_settings.engine import service as engine

    if settings is not None:
        hit = engine.spec_override_for(settings, rec.record_no, model, sp.material)
        if hit:
            return SpecInfo(value=str(hit["spec"]), source="설정")
    mats = [sp.material] if sp.material else list(rec.materials)
    if not families_in(mats):
        return SpecInfo()
    notes: list[str] = []
    depth = spec_conditions(f"{sp.part} {sp.material}")
    numbers = _from_numbers(rec, sp, table)
    if depth:
        v = " / ".join(depth)
        if sp.spec and depth[0] in sp.spec:
            v = sp.spec  # 실적DB 값이 성적서와 같고 '가열조리용'처럼 더 자세함
        else:
            v = _with_heat(v, sp.material)
        if numbers and not same_spec(numbers, v):
            notes.append(f"성적서 숫자로는 {numbers}")
        info = SpecInfo(value=v, source="깊이 글자", numbers=numbers)
    elif numbers:
        info = SpecInfo(value=numbers, source="성적서 숫자")
    elif unit := unit_conditions(sp.part, [sp.material or "", *rec.materials], table):
        v = sp.spec if sp.spec and unit[0] in sp.spec else _with_heat(" / ".join(unit), sp.material)
        info = SpecInfo(value=v, source="시험 단위")
    else:
        return SpecInfo(value=sp.spec, source="실적DB" if sp.spec else "")
    if sp.spec and not same_spec(sp.spec, info.value):
        notes.append(f"실적DB 기록: {sp.spec} (성적서와 다름)")
    info.note = " · ".join(notes)
    return info
