"""배포 서버가 드라이브 서류를 직접 읽어 채우기 (HS 요청 12/13). 담당: KHS [신규]

이 PC 프로그램은 [드라이브에서 가져오기]로 드라이브 서류를 읽어 실적·검역 리스트를 만든다. 배포(Vercel) 서버는
켜질 때마다 빈 DB(/tmp)라, 같은 드라이브 서류를 같은 함수로 다시 읽는다.
- 순서: ① 실적 = 화주 폴더 '현품 사진 및 라벨'(a2 import_from_drive, 기존 함수 그대로)
        ② 검역 리스트 = 화주 폴더 '처리완료'·'선적서류'의 선적 건 폴더(폴더 1개 = 선적 1건, 서류 올리기와 같은 import_files)
- 배포에서는 읽기만 한다: 폴더를 옮기지 않고(처리완료 이동 없음), 시트에 쓰지 않는다(시트 쪽에서 막음).
- Vercel 함수 시간 제한 때문에 한 번 부를 때 한 단계(실적 또는 선적 건 1개)만 하고 남은 수를 돌려준다.
  화면이 끝날 때까지 다시 부른다.
- 진행 기록은 DATA_DIR/drive_reload.json(서버 /tmp, 서버가 다시 뜨면 처음부터).
- 이 PC에서는 하지 않는다(이미 읽은 결과가 있고, 같은 서류를 두 번 넣지 않게).
"""

import json

from app.core import config
from app.core.config import get_settings
from app.core.storage import drive, google_auth

STATE_FILE = "drive_reload.json"
RECORDS = "records"


def _path():
    return get_settings().data_path / STATE_FILE


def _load() -> dict:
    p = _path()
    try:
        return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
    except (OSError, ValueError):
        return {}


def _save(data: dict) -> None:
    _path().write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


def _done_folders(shipper_id: str, h: dict[str, str]) -> tuple[list[dict], str]:
    """화주 폴더의 선적 건 폴더 [{id, name}]: '처리완료' 안 + '선적서류' 안(아직 안 옮긴 건). 못 찾으면 ([], 이유).
    배포 서버에는 화주 폴더 연결 기록이 없어 접수 폴더 목록에서 이름으로 고른다(pick_folder, 저장 안 함)."""
    from app.a1_history.archive.service import _done_folder
    from app.a4_settings.drive_folders.service import CONNECTED, pick_folder

    root = get_settings().drive_inbox_folder_id
    if not root:
        return [], "DRIVE_INBOX_FOLDER_ID 없음"
    found = pick_folder(shipper_id, drive.list_children(root, h))
    if found[0] != CONNECTED:
        return [], "드라이브에서 이 화주 폴더를 찾지 못했습니다"
    out: dict[str, dict] = {}
    done = _done_folder(found[2], h)
    if done:
        for c in drive.list_children(done, h):
            if c.get("mimeType") == drive.FOLDER_MIME:
                out[c["id"]] = {"id": c["id"], "name": c.get("name", "")}
    shipping = drive.shipper_shipping_folder(found[2], h)
    if shipping:
        items, _ = drive.shipment_folders([("shipper", "", shipping)])
        for it in items:
            out.setdefault(it["folder_id"], {"id": it["folder_id"], "name": " / ".join(it["path"])})
    if not out:
        return [], "화주 폴더의 처리완료·선적서류에 선적 건 폴더가 없습니다"
    return sorted(out.values(), key=lambda c: c["name"]), ""


def status(shipper_id: str) -> dict:
    """{needed, done, total, finished, reason}. needed = 배포 서버이고 아직 다 안 읽음."""
    if not config.ON_VERCEL:
        return {"needed": False, "done": 0, "total": 0, "finished": True, "reason": ""}
    st = _load().get(shipper_id) or {}
    finished = bool(st.get("finished"))
    return {
        "needed": not finished,
        "done": len(st.get("steps", [])),
        "total": st.get("total", 0),
        "finished": finished,
        "reason": st.get("reason", ""),
    }


def step(shipper_id: str) -> dict:
    """한 단계만 읽는다. → status()와 같은 모양 + last(이번에 한 일)."""
    if not config.ON_VERCEL:
        return {**status(shipper_id), "last": "이 PC에서는 하지 않음"}
    h = google_auth.headers()
    if not h or not drive.status()["ok"]:
        return {
            **status(shipper_id),
            "needed": False,
            "reason": "구글 드라이브 연결 필요",
            "last": "",
        }
    data = _load()
    st = data.setdefault(shipper_id, {"steps": []})
    if st.get("finished"):
        return {**status(shipper_id), "last": ""}
    folders, why = _done_folders(shipper_id, h)
    st["total"] = 1 + len(folders)
    steps: list[str] = st["steps"]
    if RECORDS not in steps:
        last = _read_records(shipper_id)
        steps.append(RECORDS)
    else:
        todo = [f for f in folders if f["id"] not in steps]
        if todo:
            last = _read_shipment(shipper_id, todo[0])
            steps.append(todo[0]["id"])
        else:
            last = ""
    if all(f["id"] in steps for f in folders) and RECORDS in steps:
        st["finished"] = True
        st["reason"] = why
    _save(data)
    return {**status(shipper_id), "last": last}


def _read_records(shipper_id: str) -> str:
    from app.a2_registry.drive_import.service import import_from_drive
    from app.a3_judge.material.codes import load_known_names

    out = import_from_drive(shipper_id, load_known_names())
    if not out.get("ok"):
        return f"실적: {out.get('reason', '')}"
    return f"실적 {len(out.get('records', []))}건"


def _read_shipment(shipper_id: str, folder: dict) -> str:
    from app.a0_reader.sources.service import import_files

    got = []
    for f in drive.files_in(folder["id"]):
        d = drive.download_doc(f)
        if d:
            got.append((f["id"], d[0], d[1]))
    if not got:
        return "서류 없는 폴더"
    res = import_files(shipper_id, "drive", folder["name"], got)  # 옮기지 않음(처리완료 그대로)
    return f"선적 건 {res.get('rows', 0)}행"
