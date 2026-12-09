"""재질 오타 자동 정리(material/equiv.typo_of)가 안전한지 공식 재질 코드명 전체로 시험한다. 읽기만.

    python scripts/check_typo_safety.py            # Supabase material_codes(공식 목록)
    python scripts/check_typo_safety.py --names a.txt   # 줄마다 이름 1개인 파일

공식 이름마다 1~2글자 빠짐·바뀜·더해짐 오타를 만들어 typo_of에 넣는다.
- 위험: 다른 공식 이름으로 고쳐짐 (0건이어야 안전)
- 고침: 원래 이름으로 고쳐짐 · 그대로: 고치지 않음(확인 필요로 남음, 안전)
"""

import argparse
import itertools
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.a3_judge.material.equiv import squash, typo_of  # noqa: E402


def typos(name: str, alphabet: str):
    n = len(name)
    for i in range(n):  # 1글자 빠짐
        yield name[:i] + name[i + 1 :]
    for i, j in itertools.combinations(range(n), 2):  # 2글자 빠짐
        yield name[:i] + name[i + 1 : j] + name[j + 1 :]
    for i in range(n):  # 1글자 바뀜·더해짐
        for ch in alphabet:
            if ch != name[i]:
                yield name[:i] + ch + name[i + 1 :]
            yield name[:i] + ch + name[i:]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--names")
    a = ap.parse_args()
    if a.names:
        known = frozenset(x.strip() for x in Path(a.names).read_text(encoding="utf-8").splitlines() if x.strip())
    else:
        from app.a3_judge.material.codes import load_known_names

        known = load_known_names()
    if not known:
        sys.exit("공식 재질 코드명 목록을 못 읽음(Supabase 연결 확인)")
    sq = {squash(k) for k in known}
    alphabet = "".join(sorted({c for k in known for c in k if c not in "()（） "}))
    count: Counter[str] = Counter()
    risky: list[tuple[str, str, str]] = []
    for name in sorted(known):
        for t in set(typos(name, alphabet)):
            if not t or squash(t) in sq:
                continue  # 다른 공식 이름 그 자체면 오타가 아님
            got = typo_of(t, known)
            if not got:
                count["그대로"] += 1
            elif squash(got) == squash(name):  # 표기만 다른 같은 이름(스테인레스 스틸 등)
                count["고침"] += 1
            else:
                count["위험"] += 1
                risky.append((name, t, got))
    print(f"공식 이름 {len(known)}개 · 시험 오타 {sum(count.values())}개")
    print(f"고침 {count['고침']} · 그대로(확인 필요) {count['그대로']} · 위험 {count['위험']}")
    for name, t, got in risky[:30]:
        print(f"  위험: '{t}' (원래 {name}) → {got}")


if __name__ == "__main__":
    main()
