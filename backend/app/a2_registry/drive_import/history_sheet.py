"""드라이브 '검역 이력 공유본' 시트 → 실적(실적접수번호·승인일). google-test 브랜치 전용(PR 안 함, LSY 12/04).

서류접수 폴더(DRIVE_INBOX_FOLDER_ID) 맨 위에 있는 구글 시트. '실적접수번호 (승인일)' 칸(V열)에
'{실적접수번호} (20XX.XX.XX)'로 적혀 있다(체크용). 시트 순서: 1번째 = A사, 3번째 = B사(LSY 확인 12/04).
- 검증용 파일이라 이 칸(실적번호·승인일)만 읽는다. 모델·재질·제조사 등 다른 칸은 쓰지 않는다(LSY 12/04).
- 이미 있는 실적의 승인일은 덮지 않는다. 새로 만든 실적은 메모에 "확인 필요".
- 읽기만 한다(드라이브 쓰기·이동 없음).
"""

import io
import re

from openpyxl import load_workbook

from app.core.schema.fields import Evidence
from app.core.schema.history import C_RECORD
from app.core.schema.record import Record
from app.core.storage import drive
from app.core.storage import work_db_more as store

SHEET_INDEX = {"A": 0, "B": 2}  # 화주 → 시트 순서(0부터)
NAME_RE = re.compile(r"검역\s*이력.*공유")
CELL_RE = re.compile(r"(\d{12})\s*\(?\s*(\d{4})[.\-/](\d{1,2})[.\-/](\d{1,2})")
REF = "drive-sheet:검역이력공유본"


def find_sheet(root_id: str, h: dict[str, str]) -> dict | None:
    for k in drive.list_children(root_id, h):
        if k.get("mimeType") == drive.SHEET_MIME and NAME_RE.search(str(k.get("name", ""))):
            return k
    return None


def _norm(s: object) -> str:
    return re.sub(r"\s+", "", str(s or ""))


def parse_rows(data: bytes, shipper_id: str) -> list[dict]:
    """시트 → [{record_no, approved_on}]. '실적접수번호 (승인일)' 칸만 읽는다. 번호 없는 줄은 뺀다."""
    idx = SHEET_INDEX.get(shipper_id)
    if idx is None:
        return []
    wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    if idx >= len(wb.worksheets):
        return []
    rows = list(wb.worksheets[idx].iter_rows(values_only=True))
    head_i, col = -1, 21  # 머리글을 못 찾으면 V열
    for i, r in enumerate(rows[:15]):
        names = [_norm(v) for v in r]
        hit = [
            j for j, n in enumerate(names) if n == _norm(C_RECORD) or n.startswith("실적접수번호")
        ]
        if hit:
            head_i, col = i, hit[0]
            break
    out, seen = [], set()
    for r in rows[head_i + 1 :]:
        v = str(r[col]) if col < len(r) and r[col] is not None else ""
        m = CELL_RE.search(v)
        if not m or m.group(1) in seen:
            continue
        seen.add(m.group(1))
        out.append(
            {
                "record_no": m.group(1),
                "approved_on": f"{m.group(2)}-{int(m.group(3)):02d}-{int(m.group(4)):02d}",
            }
        )
    return out


def register(shipper_id: str, items: list[dict]) -> list[str]:
    """실적번호·승인일만 등록. 있는 승인일은 덮지 않는다. 돌려주는 값: 등록·갱신한 실적번호."""
    saved = []
    for it in items:
        no = it["record_no"]
        got = store.get_record(no)
        rec = got[0] if got else Record(record_no=no)
        rec.approved_on = rec.approved_on or it["approved_on"]
        if all(e.ref != REF for e in rec.evidence):
            rec.evidence.append(
                Evidence(
                    source="HISTORY",
                    ref=REF,
                    note="드라이브 검역 이력 공유본 '실적접수번호 (승인일)' 칸",
                )
            )
            if not got:
                rec.memo = "검역 이력 공유본(검증용)에서 번호·승인일만 가져옴 - 확인 필요"
        store.save_record(rec, shipper_id)
        saved.append(no)
    return saved


def import_sheet(shipper_id: str, root_id: str, h: dict[str, str]) -> tuple[list[str], str]:
    """(등록한 실적번호, 안내 문구). 시트가 없거나 못 읽어도 예외 없이 이유만."""
    f = find_sheet(root_id, h)
    if not f:
        return [], "서류접수 폴더에 '검역 이력 공유본' 시트가 없음"
    try:
        d = drive.download_doc(f)
        items = parse_rows(d[1], shipper_id) if d else []
    except Exception:  # noqa: BLE001
        return [], "검역 이력 공유본을 읽지 못함"
    return register(shipper_id, items), f"검역 이력 공유본에서 {len(items)}줄"
