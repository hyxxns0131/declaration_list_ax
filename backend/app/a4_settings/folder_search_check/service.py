"""기업 설정 '자료 폴더 검색 기준' [검색 확인]: 저장된 기준으로 실제 드라이브 자료 폴더 검색이 되는지 한 번 확인한다.
담당: JUJ (12/07). 화면이 성공 문구를 보일지는 이 응답(실제 검색 결과)만으로 정한다 — 설정 조회·저장 성공이나 테스트 결과로 정하지 않는다.

- 확인 범위: 그 화주의 자료 폴더(드라이브 '{화주 폴더}/{자료 폴더}')에서 **저장된 기준의 폴더 1개**(이름순 첫 폴더)를 골라
  그 이름(모델번호 또는 실적번호)을 입력값으로 실제 검색 함수(a3_judge.model_docs.find_model_docs, LSY 공개 함수)를 부른다.
  - 'model': 실적번호 이름이 아닌 폴더 / 'record': 실적번호 이름 폴더(자료 폴더 안 → 없으면 화주 폴더 바로 아래, 검색 함수와 같은 범위).
  - 전체 폴더를 돌며 반복 조회하지 않는다(폴더 1개만). 다른 화주 폴더는 보지 않는다.
- 성공 = 폴더를 찾음 + 돌려준 기준이 저장된 기준과 같음 + 돌려준 경로가 그 화주 폴더 안의 입력값 폴더.
  폴더를 찾은 것(folder_found)과 파일이 있는 것(file_count)은 따로 돌려준다(빈 폴더는 성공이지만 파일 0).
- 드라이브는 읽기만 한다(core drive.list_children = GET, 검색 함수도 읽기만). 폴더·파일 ID·파일 이름은 응답에 넣지 않는다.
  입력값(폴더 이름)은 core/masking으로 실제 화주명만 가려 보낸다. 화주명 목록이 없으면 이름을 보내지 않는다(drive_folders와 같은 기준).
- 품목에 맞는 실적인지 판정하지 않는다. 폴더 검색이 되는지만 본다.
"""

import httpx

from app.a3_judge.history_lookup.model_key import same_model
from app.a3_judge.model_docs import service as model_docs
from app.a4_settings.engine.service import folder_search_basis
from app.core import masking
from app.core.config import get_settings
from app.core.storage import drive, google_auth


def _child(parent: str, names: list[str], h: dict[str, str]) -> dict | None:
    kids = [k for k in drive.list_children(parent, h) if k.get("mimeType") == drive.FOLDER_MIME]
    for want in names:
        for k in kids:
            if k.get("name") == want:
                return k
    return None


def _sample(
    basis: str, docs_kids: list[dict], shipper_id_folder: str, h: dict[str, str]
) -> str | None:
    """저장된 기준의 폴더 이름 1개(이름순 첫 번째). 'record'는 자료 폴더 안에 없을 때만 화주 폴더 바로 아래를 한 번 더 본다."""
    folders = [k for k in docs_kids if k.get("mimeType") == drive.FOLDER_MIME]
    if basis == "model":
        names = sorted(
            str(k.get("name", ""))
            for k in folders
            if not model_docs.record_key(str(k.get("name", "")))
        )
        return names[0] if names else None
    names = sorted(
        str(k.get("name", "")) for k in folders if model_docs.record_key(str(k.get("name", "")))
    )
    if not names:
        root = [
            k
            for k in drive.list_children(shipper_id_folder, h)
            if k.get("mimeType") == drive.FOLDER_MIME
        ]
        names = sorted(
            str(k.get("name", "")) for k in root if model_docs.record_key(str(k.get("name", "")))
        )
    return names[0] if names else None


def _shown(name: str | None) -> str | None:
    names = masking.all_names()
    return masking.mask_text(name, names) if name and names else None


def check(shipper_id: str) -> dict:
    """{status, ok, basis, sample_kind, sample, folder_found, returned_basis, file_count, empty}.
    status: ok | basis_not_set | drive_not_connected | shipper_folder_missing | docs_folder_missing |
            no_sample_folder | not_found | mismatch | drive_error. ok=True는 status='ok'일 때만."""
    basis = folder_search_basis(shipper_id)
    out: dict = {
        "status": "",
        "ok": False,
        "basis": basis,
        "sample_kind": basis,
        "sample": None,
        "folder_found": False,
        "returned_basis": None,
        "file_count": 0,
        "empty": False,
    }
    if basis is None:
        return {**out, "status": "basis_not_set"}
    if not drive.status()["ok"]:
        return {**out, "status": "drive_not_connected"}
    h = google_auth.headers()
    if not h:
        return {**out, "status": "drive_not_connected"}
    try:
        shipper = _child(
            get_settings().drive_inbox_folder_id, model_docs.shipper_folder_names(shipper_id), h
        )
        if not shipper:
            return {**out, "status": "shipper_folder_missing"}
        docs = _child(shipper["id"], [model_docs.MODEL_DOCS_DIR], h)
        if not docs:
            return {**out, "status": "docs_folder_missing"}
        sample = _sample(basis, drive.list_children(docs["id"], h), shipper["id"], h)
        if not sample:
            return {**out, "status": "no_sample_folder"}
        out["sample"] = _shown(sample)
        got = model_docs.find_model_docs(
            shipper_id, sample if basis == "model" else "", sample if basis == "record" else ""
        )
    except httpx.HTTPError:
        return {**out, "status": "drive_error"}
    files = got.get("files") or []
    # 빈 폴더도 '폴더를 찾음'(검색 함수는 ok=False + '비어 있음' 이유로 돌려준다)
    found = bool(got.get("ok")) or (not files and "비어 있음" in str(got.get("reason", "")))
    out.update(
        folder_found=found,
        returned_basis=got.get("basis") if found else None,
        file_count=len(files),
    )
    if not found:
        reason = str(got.get("reason", ""))
        return {
            **out,
            "status": "drive_error" if "읽지 못함" in reason or "미연결" in reason else "not_found",
        }
    path = str(got.get("path", ""))
    last = path.rsplit("/", 1)[-1]
    same_folder = path.startswith(f"{shipper['name']}/") and (
        same_model(last, sample)
        if basis == "model"
        else model_docs.record_key(last) == model_docs.record_key(sample)
    )
    if got.get("basis") != basis or not same_folder:
        return {**out, "status": "mismatch"}
    return {**out, "status": "ok", "ok": True, "empty": not files}
