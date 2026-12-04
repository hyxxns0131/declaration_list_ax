"""한 번만 실행: 기능 2(서류 등록) 화주 자료를 모두 지우고 처음부터 다시 가져오기 위한 정리 (LSY 12/04).

지우는 것 (그 화주만)
- 실적(records), 제품별 재질·제조업소(products), 등록 후보(uploads), 그 실적의 만료 알림 기록(alerts_sent)
- 해외제조업소 코드(factories): 이 화주 자료에만 나오는 코드만. 다른 화주 자료에도 있거나 담당자가 넣은 코드는 남김
- PC 파일 data/registry/<화주>/ 와 data/registry/sheet_raw_<화주>.json → 지우지 않고 백업 폴더로 옮김
지우기 전에 로컬 DB를 data/backup/<시각>/app.db로 백업한다.
되돌리기: 백엔드를 끄고 data/app.db를 백업 파일로 바꾸고, 옮긴 파일을 data/registry/로 되돌린다.
화면에는 개수만 찍는다. 백엔드를 끈 뒤 실행한다.

실행: cd backend && python scripts/reset_registry.py A [--dry-run]
"""

import argparse
import json
import shutil
import sqlite3
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.config import get_settings  # noqa: E402


def _codes(conn: sqlite3.Connection, where: str, args: tuple) -> set[str]:
    out: set[str] = set()
    for (d,) in conn.execute(f"select data from records where {where}", args):
        out.add(str(json.loads(d).get("factory_code") or ""))
    for (d,) in conn.execute(f"select data from products where {where}", args):
        j = json.loads(d)
        out.add(str(j.get("maker_code") or j.get("factory_code") or ""))
    return out - {""}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("shipper_id", help="화주 id (예: A)")
    ap.add_argument("--dry-run", action="store_true", help="지우지 않고 개수만")
    a = ap.parse_args()
    sid = a.shipper_id
    s = get_settings()
    conn = sqlite3.connect(s.path(s.local_db_path))
    nos = [r for (r,) in conn.execute("select record_no from records where shipper_id = ?", (sid,))]
    n_prod = conn.execute("select count(*) from products where shipper_id = ?", (sid,)).fetchone()[
        0
    ]
    n_up = conn.execute("select count(*) from uploads where shipper_id = ?", (sid,)).fetchone()[0]
    mine = _codes(conn, "shipper_id = ?", (sid,))
    others = _codes(conn, "shipper_id <> ?", (sid,))
    facs = [
        c
        for (c,) in conn.execute("select code from factories where source <> '담당자'")
        if c in mine and c not in others
    ]
    reg = s.data_path / "registry"
    files = [p for p in (reg / sid, reg / f"sheet_raw_{sid}.json") if p.exists()]
    print(
        f"화주 {sid}: 실적 {len(nos)}개 · 제품 {n_prod}개 · 등록 후보 {n_up}개 · "
        f"해외제조업소 코드 {len(facs)}개 · PC 파일·폴더 {len(files)}개"
    )
    if a.dry_run:
        print("--dry-run: 지우지 않음")
        return
    backup = s.data_path / "backup" / time.strftime("%Y%m%d_%H%M%S")
    backup.mkdir(parents=True, exist_ok=True)
    dst = sqlite3.connect(backup / "app.db")
    conn.backup(dst)
    dst.close()
    for p in files:
        shutil.move(str(p), str(backup / p.name))
    with conn:
        conn.executemany("delete from alerts_sent where record_no = ?", [(n,) for n in nos])
        conn.execute("delete from records where shipper_id = ?", (sid,))
        conn.execute("delete from products where shipper_id = ?", (sid,))
        conn.execute("delete from uploads where shipper_id = ?", (sid,))
        conn.executemany("delete from factories where code = ?", [(c,) for c in facs])
    conn.close()
    print(f"지움. 백업: {backup}")
    print("이제 백엔드를 켜고 탭 2에서 드라이브 가져오기를 다시 하세요.")


if __name__ == "__main__":
    main()
