"""규칙 버전 이름 = 검역이력 엑셀 파일 이름(회의 결정 12/05). 담당: JUJ

이름 형식: '<가명>_규칙_v<번호>_<시작일>-<마지막 날>'  예: A사_규칙_v1_시작일미상-20261205
파일 이름: 이름 + '.xlsx'                       예: A사_규칙_v1_시작일미상-20261205.xlsx
- 날짜는 YYYYMMDD. 시작일을 모르면 '시작일미상', 마지막 날이 없으면 '미정'.
- 같은 날 여러 번 바꿔도 버전 번호로 구분한다.
- 지금 적용 중인 규칙(아직 버전이 아님)은 '<가명>_규칙_현재_<시작일>-진행중'.
- 이 PC에만 보관한 기록(새 화주)은 번호 대신 고정 식별자: '<가명>_규칙_보관-<보관 key>_<시작일>-<마지막 날>'.
화면에 보이는 버전 이름과 내려받는 파일 이름은 이 파일의 함수 한 곳에서만 만든다.
Supabase에 이미 저장된 name 칸은 고치지 않는다(과거 기록 그대로, 5-6). 화면은 저장된 칸(번호·기간)으로 이 이름을 만든다.

번호: Supabase 기록은 core version_no만 쓴다(PC 보관 기록 수를 더하지 않는다) → 다른 PC·재조회·전송 뒤에도 같은 이름.
      마지막 날은 처음 기록한 값을 쓴다(예전 정정 줄이 있어도 이름이 바뀌지 않음, service._version_named).

결과물 범위(HS 결정 12/04 (가), AGENTS 5-6): 버전 기록에는 확인함·승인 행만 들어가고 미확정 행은 개수(counts.unconfirmed)만 남는다.
화면·엑셀에 이 범위를 함께 적는다(snapshot_note). 개수가 없는 옛 기록은 0으로 추정하지 않는다.
"""

import re
from io import BytesIO

START_UNKNOWN = "시작일미상"
END_UNKNOWN = "미정"
IN_PROGRESS = "진행중"
CURRENT = "현재"
XLSX = ".xlsx"
HELD = "보관"
NOTE_FINAL = "확인함·승인 행만 기록 / 미확정 {n}행 제외"
NOTE_FINAL_UNKNOWN = "확인함·승인 행만 기록 / 미확정 제외 행 수 확인 불가"
NOTE_CURRENT = "지금 검역이력 행 전체(확정 안 된 행 포함)"
NOTE_NO_ROWS = "결과물 없음: 처리한 검역이력 행이 없습니다(미설정 항목이 남아 처리 전)"  # 12/09
NOTE_SNAPSHOT_ERROR = (
    "결과물 미기록: 저장할 때 검역이력 결과물을 읽지 못해(조회 오류) 규칙만 기록했습니다"  # 12/09
)
NOTE_INCOMPLETE = (  # 12/09: 행은 있는데 미설정 때문에 결과물을 못 만든 기록(규칙만 남음)
    "결과물 미기록: 미설정 항목이 남아 검역이력 {rows}행을 결과물로 만들 수 없었습니다(정할 항목: {labels})"
)
_UNSAFE = re.compile(r'[\\/:*?"<>|\s]+')  # 파일 이름에 못 쓰는 글자·공백


def day(value: str | None) -> str | None:
    """'2026-12-05'·'2026-12-05T10:00:00+09:00' → '20261205'. 날짜가 아니면 None."""
    m = re.match(r"^(\d{4})-(\d{2})-(\d{2})", str(value or ""))
    return "".join(m.groups()) if m else None


def _part(text: str) -> str:
    return _UNSAFE.sub("", text) or "-"


def version_label(pseudonym: str, number: int | None, start: str | None, end: str | None) -> str:
    """버전 이름. number=None이면 지금 적용 중인 규칙('현재', 마지막 날 '진행중')."""
    head = f"v{int(number)}" if number is not None else CURRENT
    first = day(start) or START_UNKNOWN
    last = day(end) or (END_UNKNOWN if number is not None else IN_PROGRESS)
    return f"{_part(pseudonym)}_규칙_{head}_{first}-{last}"


def held_label(pseudonym: str, key: str, start: str | None, end: str | None) -> str:
    """이 PC에만 보관한 기록의 이름: 번호 대신 보관 key(고정) — Supabase 번호와 섞이지 않고, 기록이 늘어도 바뀌지 않는다."""
    first = day(start) or START_UNKNOWN
    last = day(end) or END_UNKNOWN
    tag = f"{HELD}-{_part(key)}" if key else HELD
    return f"{_part(pseudonym)}_규칙_{tag}_{first}-{last}"


def snapshot_note(snapshot: dict | None, past: bool) -> str:
    """결과물 범위 안내. past=False(지금 보기)는 지금 행 전체. 과거 기록은 확정 행만 + 제외 개수(없으면 '확인 불가')."""
    reason = (snapshot or {}).get("empty_reason")
    if reason == "no_rows":  # versions.service.NO_ROWS (12/09)
        return NOTE_NO_ROWS
    if reason == "snapshot_error":  # versions.service.SNAPSHOT_ERROR (12/09)
        return NOTE_SNAPSHOT_ERROR
    if reason == "settings_incomplete":  # versions.service.SETTINGS_INCOMPLETE (12/09)
        counts = (snapshot or {}).get("counts") or {}
        labels = ", ".join((snapshot or {}).get("unset_labels") or []) or "-"
        return NOTE_INCOMPLETE.format(rows=counts.get("not_recorded_rows", 0), labels=labels)
    if not past:
        return NOTE_CURRENT
    counts = (snapshot or {}).get("counts") or {}
    n = counts.get("unconfirmed")
    if counts.get("only_final") and isinstance(n, int) and not isinstance(n, bool):
        return NOTE_FINAL.format(n=n)
    return NOTE_FINAL_UNKNOWN


def filename(label: str) -> str:
    """내려받는 검역이력 엑셀의 기본 이름 = 버전 이름 + .xlsx"""
    return f"{label}{XLSX}"


def history_xlsx(snapshot: dict | None, note: str = "", sheet: str = "검역이력") -> bytes | None:
    """기록에 보관된 검역이력 결과물(snapshot.history: columns·rows)을 엑셀로. 현재 행을 다시 읽지 않는다.
    1행 = 결과물 범위 안내(note), 2행 = 열 이름, 3행부터 값(검역이력 시트와 같은 배치, 빈 줄 = 신고건 경계).
    결과물이 없으면 None. 값은 보관된 글자 그대로 쓴다."""
    from openpyxl import Workbook

    hist = (snapshot or {}).get("history") or {}
    cols = hist.get("columns") or []
    if not cols:
        return None
    wb = Workbook()
    ws = wb.active
    ws.title = sheet
    ws.append([note])
    ws.append([str(c) for c in cols])
    for row in hist.get("rows") or []:
        ws.append(["" if v is None else v for v in (row or [])])
    ws.freeze_panes = "A3"
    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()
