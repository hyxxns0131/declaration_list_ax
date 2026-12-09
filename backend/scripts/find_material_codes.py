"""식약처 재질 코드명 찾기(읽기만). 담당: LSY 12/09

사용(backend 폴더에서):
    python scripts/find_material_codes.py 금속 스테인 불소
낱말이 들어간 공식 재질 코드명과 약어표를 보여 준다. Supabase 공개 표(material_codes·material_aliases)만 읽는다.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.storage.public_db import select_public  # noqa: E402


def main(words: list[str]) -> None:
    codes = select_public("material_codes", {"select": "name,code"})
    aliases = select_public("material_aliases", {"select": "alias,name"})
    print(f"재질 코드 {len(codes)}개, 약어 {len(aliases)}개 읽음\n")
    for w in words:
        print(f"== '{w}' ==")
        hit = sorted({(r.get("name") or "", r.get("code") or "") for r in codes if w in (r.get("name") or "")})
        for name, code in hit:
            print(f"  코드명: {name}  ({code})")
        for a in aliases:
            if w in (a.get("alias") or "") or w in (a.get("name") or ""):
                print(f"  약어: {a.get('alias')} → {a.get('name')}")
        if not hit:
            print("  코드명 없음")
        print()
    exact = [w for w in words if any((r.get("name") or "") == w for r in codes)]
    print("정확히 같은 코드명이 있는 낱말:", ", ".join(exact) or "없음")


if __name__ == "__main__":
    main(sys.argv[1:] or ["금속제"])
