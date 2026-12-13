"""[AI] 제조사 주소 표기 차이 판단(제안서 3번 'DONG CHENG' ↔ 'DONGCHENG'). 담당: LSY [신규] A3-3 (12/09)

- 규칙 점수(address.addr_score)로 못 고를 때, 담당자가 [AI로 주소 비교]를 누를 때만 부른다(AGENTS 7-6).
- 보내는 것: 서류 제조사 주소 1줄 + 등록 공장 코드·주소(식약처 공개 정보) 최대 MAX_CANDIDATES개. 화주 정보 없음.
  core/llm이 화주명 가리기를 한 번 더 한다. LLM_ENABLED=false·키 없음이면 None → '직접 확인'.
- 결과는 참고 의견일 뿐 제조사 칸을 바꾸지 않는다. 목록 밖 코드는 버린다.
"""

from typing import Literal

from pydantic import BaseModel
from pydantic import Field as PField

from app.core import llm

PROMPT = ("a3_judge/factory_match", 1)
MAX_CANDIDATES = 6  # 규칙 점수 상위만(토큰 아끼기) — 설정값으로 옮길지 확인 필요


class AiVerdict(BaseModel):
    code: str
    verdict: Literal["same", "different", "unknown"] = "unknown"
    reason: str = ""


class AiFactoryAnswer(BaseModel):
    pick: str = ""
    results: list[AiVerdict] = PField(default_factory=list)


def compare(doc_address: str, candidates: list[dict]) -> dict:
    """{ok, pick, results:[{code, verdict, reason}], note}"""
    cands = [
        {"code": str(c.get("code") or ""), "address": str(c.get("address") or "")}
        for c in sorted(candidates, key=lambda c: -float(c.get("score") or 0))
        if c.get("code") and c.get("address")
    ][:MAX_CANDIDATES]
    if not doc_address.strip():
        return {
            "ok": False,
            "pick": "",
            "results": [],
            "note": "서류에 제조사 주소가 없어 비교할 수 없음",
        }
    if not cands:
        return {"ok": False, "pick": "", "results": [], "note": "비교할 등록 공장 주소가 없음"}
    ans = llm.call_structured(
        *PROMPT, {"doc_address": doc_address, "candidates": cands}, AiFactoryAnswer
    )
    if ans is None:
        return {
            "ok": False,
            "pick": "",
            "results": [],
            "note": "AI 의견을 받지 못함(AI 꺼짐·키 없음·화주명 목록 없음 등) — 직접 확인",
        }
    codes = {c["code"] for c in cands}
    results = [
        {"code": r.code, "verdict": r.verdict, "reason": r.reason[:160]}
        for r in ans.results
        if r.code in codes
    ]
    sames = [r["code"] for r in results if r["verdict"] == "same"]
    pick = ans.pick if ans.pick in codes and sames == [ans.pick] else ""
    return {"ok": True, "pick": pick, "results": results, "note": ""}
