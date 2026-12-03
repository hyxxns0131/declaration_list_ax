"""라벨에서 못 맞춘 재질 표기 → 재질 코드명 후보. 담당: LSY [신규] A3-7 (12/01 LSY: ①~⑤ 추천대로)

순서: ① 전에 고른 값(learn.recall, AI 안 부름) → ② 담당자가 [AI 후보]를 누를 때만 AI(core/llm.call_structured)
- AI에는 **못 맞춘 낱말 하나만** 보낸다(라벨 다른 글자·화주 정보·이미지 없음). core/llm이 화주명 가리기를 한 번 더 한다.
- 후보는 공식 재질 코드명 목록 안에 있는 것만 남긴다(목록 밖 이름은 버림). 최대 3개.
- 결과는 후보일 뿐 재질 칸을 바꾸지 않는다(사진·라벨만으로 확정 안 함, AGENTS 7-9). LLM_ENABLED=false면 AI 단계는 건너뛴다.
"""

from pydantic import BaseModel
from pydantic import Field as PField

from app.a3_judge.ai_material.learn import recall
from app.a3_judge.material.codes import load_known_names
from app.core import llm

PROMPT = ("a3_judge/material_candidates", 1)


class AiCandidate(BaseModel):
    code_name: str
    reason: str = ""


class AiAnswer(BaseModel):
    candidates: list[AiCandidate] = PField(default_factory=list)


def suggest(shipper_id: str, term: str, use_ai: bool = False) -> dict:
    """{term, remembered, candidates:[{code_name, reason, how}], note}"""
    out: dict = {"term": term, "remembered": recall(shipper_id, term), "candidates": [], "note": ""}
    if out["remembered"]:
        out["candidates"].append(
            {"code_name": out["remembered"], "reason": "", "how": "전에 고른 값"}
        )
    if not use_ai:
        return out
    known = sorted(load_known_names())
    if not known:
        out["note"] = "재질 코드명 목록을 읽지 못해 AI 후보를 받지 않음(확인 필요)"
        return out
    ans = llm.call_structured(*PROMPT, {"term": term, "code_names": known}, AiAnswer)
    if ans is None:
        out["note"] = "AI 후보를 받지 못함(AI 꺼짐·키 없음·화주명 목록 없음 등) — 직접 확인"
        return out
    have = {c["code_name"] for c in out["candidates"]}
    for c in ans.candidates:
        if c.code_name in known and c.code_name not in have and len(have) < 4:
            out["candidates"].append(
                {"code_name": c.code_name, "reason": c.reason[:120], "how": "AI 후보"}
            )
            have.add(c.code_name)
    if not any(c["how"] == "AI 후보" for c in out["candidates"]):
        out["note"] = "AI가 공식 재질 코드명 안에서 후보를 찾지 못함 — 직접 확인"
    return out
