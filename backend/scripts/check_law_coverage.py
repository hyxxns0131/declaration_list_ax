"""공전 대조 범위 확인(읽기만, 12/09 LSY). 등록된 실적의 성적서 검체 재질 ↔ 공전 기준을 읽어 온 재질.

왜: 공전 대조(a3_judge/law_check)는 공전 원문에서 기준을 읽은 재질만 대조한다(지금 유리·도자기·법랑·옹기).
    실제 실적에 자주 나오는데 기준이 없는 재질 = 넓힐 후보. 판정 칸 0 = 성적서를 다시 등록해야 함.
쓰는 법(backend 폴더에서):
    python scripts/check_law_coverage.py          # 쓸 수 있는 실적(만료 제외)
    python scripts/check_law_coverage.py --all    # 만료 실적까지
출력: 재질 이름과 개수만(화주명·실적번호·모델은 찍지 않음). 아무것도 쓰거나 바꾸지 않는다.
"""

import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.a2_registry.records.service import list_records  # noqa: E402
from app.a3_judge.law_check.compare import _law_values  # noqa: E402
from app.a3_judge.spec_class.judge_report import parse_tag, parse_verdicts  # noqa: E402
from app.a3_judge.spec_class.law_table import law_spec_table  # noqa: E402


def main(include_expired: bool) -> None:
    table = law_spec_table()
    src = table.get("_source", "") if table else ""
    print(f"공전 기준 표: {src or '읽지 못함(Supabase 연결·로그인 확인 필요)'}")
    print(f"기준을 읽은 재질: {', '.join(k for k in table if not k.startswith('_')) or '없음'}\n")
    stat: dict[str, list[int]] = defaultdict(
        lambda: [0, 0, 0, 0]
    )  # 검체·숫자 있음·공전 있음·판정 있음
    recs = [r for r in list_records() if include_expired or r.status != "만료"]
    for rec in recs:
        for sp in rec.sample_parts:
            mat = (sp.material or "(재질 비어 있음)").strip()
            unit, limits, _ = parse_tag(sp.part)
            s = stat[mat]
            s[0] += 1
            if limits:
                s[1] += 1
                if any(_law_values(mat, unit, item, table or {}) for item in limits):
                    s[2] += 1
                if parse_verdicts(sp.part):
                    s[3] += 1
    print(f"실적 {len(recs)}개{' (만료 포함)' if include_expired else ' (만료 제외)'}\n")
    head = f"{'재질':<24}{'검체':>6}{'숫자 있음':>10}{'공전 있음':>10}{'판정 있음':>10}  메모"
    print(head)
    print("-" * len(head))
    for mat, (n, num, law, ver) in sorted(stat.items(), key=lambda x: -x[1][0]):
        memo = []
        if num and not law:
            memo.append("공전 기준 없음 → 넓힐 후보")
        if num and not ver:
            memo.append("판정 없음 → 성적서 다시 등록")
        if not num:
            memo.append("시험 숫자 없음(예전 JSON 등)")
        print(f"{mat:<24}{n:>6}{num:>10}{law:>10}{ver:>10}  {' · '.join(memo)}")


if __name__ == "__main__":
    main("--all" in sys.argv)
