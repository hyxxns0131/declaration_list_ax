"""성적서 숫자 → 공전 표 판정이 어디서 멈추는지(LSY 12/09). 읽기만 함.
실행: backend 폴더에서  PYTHONIOENCODING=utf-8 python ../docs/notes/LSY/diag_report.py 202500881568 [B]"""

import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[3] / "backend"))

from app.a3_judge.spec_class.judge_report import SampleTest, judge_sample, parse_tag  # noqa: E402
from app.a3_judge.spec_class.law_table import law_spec_table  # noqa: E402
from app.core.storage import work_db_more as store  # noqa: E402

no = sys.argv[1]
sid = sys.argv[2] if len(sys.argv) > 2 else "B"
table = law_spec_table() or {}
rec = next((r for r, _ in store.list_records(sid) if r.record_no == no), None)
if not rec:
    sys.exit(f"실적 {no} 없음")
for sp in rec.sample_parts:
    unit, limits, results = parse_tag(sp.part)
    s = SampleTest(material=sp.material or (rec.materials[0] if rec.materials else ""),
                   unit=unit, limits=limits, results=results, record_no=no)
    r = judge_sample(s, table)
    print("검체 재질:", s.material, "| 단위:", unit, "| 기준:", limits)
    print("  결과:", r.outcome, "| 멈춘 단계:", r.step or "-", "| 값:", r.value or "-")
    print("  메모:", r.memo or "-")
    fam = r.family
    if fam:
        print(f"  공전 표 '{fam}' 줄:")
        for row in table.get(fam) or []:
            print("   ", {k: row.get(k) for k in ("depth_min_cm", "depth_max_cm", "flat", "heat",
                                               "volume_min_ml", "volume_max_ml", "unit", "limits", "label")})
