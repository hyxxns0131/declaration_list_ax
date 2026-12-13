"""여러 신고건 품목사항 → 구글 시트 파일 1개, 신고건마다 탭(12/09 LSY B안). 담당: LSY [신규] A3-5

- 파일 이름: 품목사항_{화주}사_YYYYMMDD_신고건 2·6·9 (3건). 같은 신고건 조합은 같은 파일을 덮어쓴다.
- 탭 이름: 신고건N_<모선>_<제조업소 코드> (한 건짜리 시트 이름 규칙과 같은 순서).
- 검사에 걸린 신고건은 탭을 만들지 않고 이유만 돌려준다. 화주명은 별칭으로 가린다(공유용).
"""

from datetime import date

from app.a3_judge.item_sheet import google_sheet as gs
from app.a3_judge.item_sheet.alias_mask import alias_values
from app.a3_judge.item_sheet.build import FORM_HEADERS, build_item_sheet
from app.a3_judge.item_sheet.bulk import _declarations, _safe, check
from app.a3_judge.item_sheet.period_rules import PeriodRules
from app.core.storage import google_auth


def book_title(shipper_id: str, numbers: list[int], on: date | None = None) -> str:
    nums = "·".join(str(n) for n in numbers)
    return f"품목사항_{shipper_id}사_{(on or date.today()):%Y%m%d}_신고건 {nums} ({len(numbers)}건)"


def tab_title(number: int, vessel: str = "", factory: str = "") -> str:
    mid = "".join(f"_{_safe(x)}" for x in (vessel.replace("모선명:", ""), factory) if x.strip())
    return f"신고건{number}{mid}"[:90]


def create_item_book(shipper_id: str, groups: list[dict], user_token: str | None = None) -> dict:
    """groups: [{declaration_id, row_ids}]. {ok, title, url, tabs:[{declaration_id, ok, title?, url?, reason?}]}"""
    folder = gs.folder_id()
    if not folder:
        return {"ok": False, "reason": f"{gs.FOLDER_ENV}가 .env에 없습니다.", "tabs": []}
    h = google_auth.headers()
    if not h:
        return {"ok": False, "reason": "구글 로그인 필요(token.json 없음 또는 만료).", "tabs": []}
    decls = {d.declaration_id: (n, d, rows) for n, d, rows in _declarations(shipper_id)}
    rules = PeriodRules(shipper_id, user_token)
    tabs, ready = [], []
    for g in groups:
        did = g.get("declaration_id") or ""
        hit = decls.get(did)
        if not hit:
            tabs.append({"declaration_id": did, "ok": False, "reason": "신고건이 없습니다."})
            continue
        number, decl, rows = hit
        ids = set(g.get("row_ids") or [])
        if ids:
            rows = [r for r in rows if r.row_id in ids]
        reasons = check(rules, rows, decl) if rows else ["고른 행이 이 신고건에 없습니다."]
        if reasons:
            tabs.append({"declaration_id": did, "ok": False, "reason": " / ".join(reasons)})
            continue
        name = alias_values([[tab_title(number, decl.key.vessel_key, decl.key.factory_code)]])[0][0]
        values = alias_values([list(FORM_HEADERS), *build_item_sheet(rows).rows])
        ready.append((did, number, name, values))
    if not ready:
        return {"ok": False, "reason": "만들 수 있는 신고건이 없습니다.", "tabs": tabs}
    title = book_title(shipper_id, sorted(n for _d, n, _t, _v in ready))
    key = "book:" + ",".join(sorted(d for d, *_ in ready))
    folder = gs.shipper_folder(folder, shipper_id, h)
    sid, url = gs._reuse(key, folder, title, h)
    if not sid:
        made = gs._call(
            "POST",
            gs.DRIVE_FILES,
            h,
            params={"supportsAllDrives": "true", "fields": "id,webViewLink"},
            json={"name": title, "mimeType": gs.SHEET_MIME, "parents": [folder]},
        )
        sid, url = made["id"], made.get("webViewLink", "")
        gs._remember(key, folder, sid, url)
    meta = gs._call("GET", f"{gs.SHEETS_API}/{sid}", h, params={"fields": "sheets.properties"})
    old = [s["properties"] for s in meta.get("sheets", [])]
    # 탭을 새로 만들고 예전 탭은 지운다(파일 안 탭만, 파일은 지우지 않음)
    reqs: list[dict] = [
        {"addSheet": {"properties": {"title": f"_tmp{i}"}}} for i in range(len(ready))
    ]
    out = gs._call("POST", f"{gs.SHEETS_API}/{sid}:batchUpdate", h, json={"requests": reqs})
    new_ids = [r["addSheet"]["properties"]["sheetId"] for r in out.get("replies", [])]
    reqs = [{"deleteSheet": {"sheetId": p["sheetId"]}} for p in old]
    reqs += [
        {"updateSheetProperties": {"properties": {"sheetId": gid, "title": t}, "fields": "title"}}
        for gid, (_d, _n, t, _v) in zip(new_ids, ready, strict=True)
    ]
    gs._call("POST", f"{gs.SHEETS_API}/{sid}:batchUpdate", h, json={"requests": reqs})
    from app.a3_judge.item_sheet.fit import sheet_requests

    fit: list[dict] = []
    for gid, (did, _n, t, values) in zip(new_ids, ready, strict=True):
        gs._call(
            "PUT",
            f"{gs.SHEETS_API}/{sid}/values/'{t}'!A1",
            h,
            params={"valueInputOption": "RAW"},
            json={"range": f"'{t}'!A1", "majorDimension": "ROWS", "values": values},
        )
        fit += sheet_requests(gid, values, header_row=0)
        tabs.append(
            {"declaration_id": did, "ok": True, "title": t, "url": f"{url.split('#')[0]}#gid={gid}"}
        )
    try:
        gs._call("POST", f"{gs.SHEETS_API}/{sid}:batchUpdate", h, json={"requests": fit})
    except Exception:  # noqa: BLE001 — 보기용(칸 너비)
        pass
    return {"ok": True, "title": title, "url": url, "tabs": tabs}
