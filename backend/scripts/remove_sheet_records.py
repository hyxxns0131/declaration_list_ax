"""한 번만 실행: 전에 '검역 이력 공유본' 시트에서 가져온 실적을 로컬 DB에서 걷어낸다 (LSY 12/04).

- 공유본 근거가 붙은 실적은 폴더·서류 근거가 같이 있어도 모두 지운다(LSY 12/04 "다 지워줘").
  폴더·서류로 만든 실적은 드라이브 가져오기를 다시 하면 공유본 없이 새로 생긴다.
- 지우기 전에 로컬 DB를 data/backup/<시각>/app.db로 백업한다.
  되돌리기: 백엔드를 끄고 data/app.db를 그 백업 파일로 바꿔 넣는다.
- 화면에는 개수만 찍는다. 백엔드를 끈 뒤 실행한다.

실행: cd backend && python scripts/remove_sheet_records.py A [--dry-run]
"""

import argparse
import sqlite3
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.a2_registry.drive_import import history_sheet as hs  # noqa: E402
from app.core.config import get_settings  # noqa: E402
from app.core.storage import work_db_more as store  # noqa: E402
from app.core.storage.local_db import transaction  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("shipper_id", help="화주 id (예: A)")
    ap.add_argument("--dry-run", action="store_true", help="지우지 않고 개수만")
    a = ap.parse_args()
    hits = [
        r for r, _ in store.list_records(a.shipper_id) if any(e.ref == hs.REF for e in r.evidence)
    ]
    only = [r for r in hits if all(e.ref == hs.REF for e in r.evidence)]
    print(
        f"공유본 근거 실적 {len(hits)}개 (지울 것 {len(only)}개, 근거만 뺄 것 {len(hits) - len(only)}개)"
    )
    if a.dry_run or not hits:
        print("지우지 않음")
        return
    s = get_settings()
    backup = s.data_path / "backup" / time.strftime("%Y%m%d_%H%M%S")
    backup.mkdir(parents=True, exist_ok=True)
    src = sqlite3.connect(s.path(s.local_db_path))
    dst = sqlite3.connect(backup / "app.db")
    src.backup(dst)
    dst.close()
    src.close()
    print(f"백업: {backup / 'app.db'}")
    with transaction() as conn:
        for r in hits:
            conn.execute("delete from records where record_no = ?", (r.record_no,))
    print(f"지움: {len(hits)}개")


if __name__ == "__main__":
    main()
