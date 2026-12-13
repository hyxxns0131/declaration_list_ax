"""재질 구분이 왜 비는지 확인(LSY 12/08). 읽기만 함. 실행: backend 폴더에서  python ../docs/notes/LSY/diag_spec.py B"""
import sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[3] / "backend"))

from app.core.storage import work_db
from app.core.schema.history import C_MATERIAL, C_SPEC, C_RECORD, C_NAME_EN, C_NAME_KO
from app.a3_judge.pipeline.service import build_context
from app.a3_judge.pipeline import judge_row as J
from app.a3_judge.spec_class.family import families_in
from app.a3_judge.material.codes import material_list
sid = sys.argv[1] if len(sys.argv) > 1 else "B"
rows = work_db.list_rows(sid)
tg = [r for r in rows if families_in(material_list(r.text(C_MATERIAL)))]
ctx = build_context(sid, rows, tg)
print("공전 표 읽음:", bool(J._law_or_rule_table(ctx)), "| 4종 재질 행:", len(tg))
for r in tg[:40]:
    nos = J._row_record_nos(r, ctx)
    print("---", r.text(C_NAME_EN) or r.text(C_NAME_KO), "| 재질:", r.text(C_MATERIAL), "| 실적칸:", r.text(C_RECORD) or "(빈칸)")
    print("   찾은 실적:", nos or "없음")
    for no in nos[:2]:
        rec = next((x for x in ctx.records if x.record_no == no), None)
        print("   ", no, "검체:", [s.part for s in rec.sample_parts][:6] if rec else "탭2에 없음")
    print("   성적서 판정:", J._spec_from_reports(r, ctx, J._law_or_rule_table(ctx)), "| 제품명:", J._spec_from_row_name(r))
    c = r.cells.get(C_SPEC)
    print("   지금 칸:", (c.final_value, c.ai_value, c.flag) if c else None)
