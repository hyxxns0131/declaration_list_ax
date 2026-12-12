"""실적관리 구글 시트 ↔ 프로그램 양방향(HS 요청 12/11). 담당: KHS [신규]

검역이력 시트 양방향(a3_judge/history_sheet/two_way.py, LSY)과 같은 방식:
- 실적 줄은 시트 맨 끝 숨긴 열 '행 id'(실적접수번호|검체 번호|모델)로 찾는다 → 시트에서 줄을 옮겨도 안 섞인다.
- 칸마다 '마지막으로 시트에 쓴 값'(base, PC의 record_sheets.json)을 기억하고 세 값을 비교한다.
  시트만 바뀜 → 프로그램에 저장(화면에서 고친 것과 같은 길, to_change) /
  프로그램만 바뀜 → 시트에 씀 / 둘 다 다르게 바뀜 → 프로그램 값 유지, '충돌'로 개수만 알림.
- 고칠 수 없는 칸(실적접수번호·업소 이름·재질 띠)과 시트에서 더하거나 지운 줄은 가져오지 않는다(실적은 서류로만 생김).
"""

ID_HEAD = "행 id(지우지 마세요)"


def row_id(x: dict) -> str:
    """실적 줄(kind=row)의 id. 실적접수번호|검체 번호|모델."""
    return f"{x['record_no']}|{x['sample']}|{x['model']}"


def ids_of(ls: list[dict]) -> list[str]:
    """lines()와 같은 길이. 실적 줄만 id(같은 id가 또 나오면 #2·#3), 나머지는 ""."""
    out: list[str] = []
    seen: dict[str, int] = {}
    for x in ls:
        if x["kind"] != "row":
            out.append(ID_HEAD if x["kind"] == "header" else "")
            continue
        base = row_id(x)
        seen[base] = seen.get(base, 0) + 1
        out.append(base if seen[base] == 1 else f"{base}#{seen[base]}")
    return out


def clean(v: object, need_text: str) -> str:
    """비교용 글자: 앞뒤 공백 빼고, 빈 칸에 보이던 '확인 필요'는 빈 값으로."""
    s = "" if v is None else str(v).strip()
    return "" if s == need_text else s


def now_rows(ls: list[dict], ids: list[str], need_text: str) -> dict[str, list[str]]:
    """{id: 지금 프로그램 칸 글자}(base와 같은 모양)."""
    return {
        i: [clean(v, need_text) for v in x["values"]]
        for x, i in zip(ls, ids, strict=True)
        if x["kind"] == "row"
    }


def diff(
    base: dict[str, list[str]],
    got: list[list[object]],
    now: dict[str, list[str]],
    edit_cols: list[int],
    id_col: int,
    need_text: str,
) -> tuple[list[tuple[str, int, str]], int]:
    """세 값 비교(순수 함수). got = 시트 3행부터 값. → ([(id, 칸 번호, 시트 값)], 충돌 수)."""
    edits: list[tuple[str, int, str]] = []
    conflicts = 0
    for r in got:
        rid = str(r[id_col]).strip() if id_col < len(r) and r[id_col] is not None else ""
        if not rid or rid not in base or rid not in now:
            continue  # id 없는 줄(시트에서 더함)·모르는 id·프로그램에서 사라진 실적은 건드리지 않는다
        for k in edit_cols:
            s = clean(r[k] if k < len(r) else "", need_text)
            b = base[rid][k] if k < len(base[rid]) else ""
            p = now[rid][k] if k < len(now[rid]) else ""
            if s == b or s == p:
                continue
            if p == b:
                edits.append((rid, k, s))
            else:
                conflicts += 1
    return edits, conflicts
