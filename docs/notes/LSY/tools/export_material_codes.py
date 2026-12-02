"""식약처 재질 코드 목록 뽑기 + 프로그램이 쓰는 재질명과 대조. 담당: LSY (12/02 기업 질문: "화면 재질명·코드가 실제 신고 명칭과 같은가")

실행 (backend 폴더에서, .env에 SUPABASE_URL·SUPABASE_ANON_KEY가 있어야 함):
  python ../docs/notes/LSY/tools/export_material_codes.py
  python ../docs/notes/LSY/tools/export_material_codes.py 스테인 유리   ← 찾을 낱말 지정(기본: 스테인)

읽는 곳: Supabase material_codes(식약처 성분코드 API·법령자료 03에서 PM이 올린 공개 표) → 없으면 data/public_seed.sql.
결과: DATA_DIR/material_codes/재질코드_대조_<날짜>.xlsx (git에 안 올라감)
  시트 '공식 코드'  : 재질 코드명·14자리 코드·출처·기준일
  시트 '약어'       : 약어 → 코드명, 그 코드명이 공식 목록에 있는지
  시트 '프로그램 표기': 프로그램이 표기 차이를 맞출 때 쓰는 말(스테인레스 등)이 공식 코드명에 들어 있는지
  시트 '찾기'       : 지정한 낱말이 들어간 공식 코드명
공개 정보(재질 이름)만 다루고 화주 자료는 읽지 않는다. 쓰기 없음(읽기만).
"""

import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[4] / "backend"))

from openpyxl import Workbook  # noqa: E402

from app.a3_judge.material.equiv import SPELLING  # noqa: E402
from app.core.config import get_settings  # noqa: E402
from app.core.storage import public_db  # noqa: E402


def _rows(table: str, cols: str) -> list[dict]:
    return public_db.select_public(table, {"select": cols}, limit=20000)


def main(words: list[str]) -> None:
    codes = _rows("material_codes", "name,code,source,as_of")
    aliases = _rows("material_aliases", "alias,name")
    if not codes:
        print("재질 코드를 읽지 못했습니다. .env의 SUPABASE_URL·SUPABASE_ANON_KEY와 인터넷 연결을 확인하세요.")
        return
    names = {str(r.get("name", "")).strip() for r in codes}
    squash = {n.replace(" ", ""): n for n in names}

    wb = Workbook()
    ws = wb.active
    ws.title = "공식 코드"
    ws.append(["재질 코드명", "코드(14자리)", "출처", "기준일"])
    for r in sorted(codes, key=lambda r: str(r.get("name", ""))):
        ws.append([r.get("name"), r.get("code"), r.get("source"), r.get("as_of")])

    ws = wb.create_sheet("약어")
    ws.append(["약어", "코드명", "공식 목록에 있음"])
    bad_alias = 0
    for r in sorted(aliases, key=lambda r: str(r.get("alias", ""))):
        ok = str(r.get("name", "")).strip() in names
        bad_alias += not ok
        ws.append([r.get("alias"), r.get("name"), "예" if ok else "아니요 - 확인 필요"])

    ws = wb.create_sheet("프로그램 표기")
    ws.append(["라벨 표기", "프로그램이 맞추는 말", "그 말이 들어간 공식 코드명", "판정"])
    for raw, to in SPELLING:
        hits = sorted(n for k, n in squash.items() if to in k)
        ws.append([raw, to, ", ".join(hits), "있음" if hits else "공식 코드명에 없음 - 확인 필요"])

    ws = wb.create_sheet("찾기")
    ws.append(["찾은 낱말", "재질 코드명", "코드(14자리)"])
    found: dict[str, list[dict]] = {}
    for w in words:
        found[w] = [r for r in codes if w in str(r.get("name", "")).replace(" ", "")]
        for r in sorted(found[w], key=lambda r: str(r.get("name", ""))):
            ws.append([w, r.get("name"), r.get("code")])

    out_dir = get_settings().data_path / "material_codes"
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / f"재질코드_대조_{date.today():%Y%m%d}.xlsx"
    wb.save(out)

    print(f"공식 재질 코드 {len(codes)}개, 약어 {len(aliases)}개 (공식 목록에 없는 약어 {bad_alias}개)")
    for w, rs in found.items():
        print(f"'{w}' 들어간 코드명 {len(rs)}개:")
        for r in rs:
            print(f"  {r.get('name')}  {r.get('code')}")
    print(f"저장: {out}")


if __name__ == "__main__":
    main(sys.argv[1:] or ["스테인"])
