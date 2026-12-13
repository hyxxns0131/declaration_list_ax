"""모델 자료(현품사진·라벨 엑셀, 수입신고서.json 등) 찾기 — 드라이브 읽기만. 담당: LSY [신규] (시연 피드백 11/27)

위치: 서류 접수(공유본, DRIVE_INBOX_FOLDER_ID) / {화주 폴더} / 현품사진 및 한글표시 사항 / {모델명} /
- 화주 폴더 이름: '{화주ID}기업'(기존 도구 가명 규칙, 예 A기업)을 먼저, 없으면 '{화주ID}'.
  화주 설정에 드라이브 폴더 이름 칸이 생기면 그 값을 먼저 쓴다(JUJ·KHS 요청 예정).
- 모델 폴더: 모델 코드가 정확히 같아야 한다(대소문자만 무시, RULES 11-2).
- 찾는 순서는 화주 설정 '자료 폴더 검색 기준'(JUJ a4_settings.engine.folder_search_basis, 12/07 연결)을 따른다.
  'model' 또는 설정 없음(None) = 모델번호 폴더 → 실적번호 폴더(예전 순서 그대로), 'record' = 실적번호 폴더 → 모델번호 폴더.
  먼저 찾은 폴더 하나만 쓴다(두 기준의 자료를 섞지 않음). 검색 범위는 그 화주 폴더 안뿐이다.
- **실적번호 폴더**(12/02 B사: 폴더 이름 = 실적접수번호 12자리)는 자료 폴더 안, 없으면 화주 폴더 바로 아래에서 찾는다. 같은 폴더 안 파일 이름은
  제각각이라(제품명·정밀(2).jpg, BOWL 4 SET.pdf 등) 이름으로 확정하지 않고, 영문 제품명과 낱말이 많이 겹치는
  순서로 보여 준다. 담당자가 '이 모델 자료'로 고르면 기억한다(photo_memory, PC 안, 파일 id만). 빈 폴더도 있다.
- 폴더를 새로 만들지 않는다(core drive.folder_path는 만들기 때문에 쓰지 않는다). 쓰기·이동·삭제 없음.
- 사진·라벨만으로 재질을 정하지 않는다(AGENTS 7-9).
- **원본 파일은 화면으로 보내지 않는다**(담당자 요청 11/30: 현품사진·라벨에 화주명·유추 정보가 있어
  프로그램 화면에 노출 금지). 화면에는 가린 파일 이름·종류만 준다. 원본은 드라이브에서 직접 본다.
  서버 안에서 읽을 때(AI 재질 후보 등)만 fetch_for_server()를 쓰고, 그 결과를 화면·로그에 내지 않는다.
"""

import re

import httpx

from app.a3_judge.history_lookup.model_key import same_model
from app.core.config import get_settings
from app.core.masking import all_names, mask_text
from app.core.storage import drive, google_auth

MODEL_DOCS_DIR = "현품사진 및 한글표시 사항"
PRECISE_PREFIX = "정밀실적"
# 목록으로 찾은 파일만 서버 안에서 읽게 한다 (file_id → 드라이브 파일 정보: id·원래 이름·종류)
_known_files: dict[str, dict] = {}


def _kind(f: dict) -> str:
    name = str(f.get("name", ""))
    if f.get("mimeType") == drive.FOLDER_MIME:
        # '정밀 실적 …'(띄어쓰기, 실제 A사 폴더 대부분)도 정밀실적 폴더(12/10)
        return "precise" if re.sub(r"\s", "", name).startswith(PRECISE_PREFIX) else "folder"
    low = name.lower()
    if low.endswith(".json"):
        if "수입신고서" in name:
            return "import_decl"
        return "test_report" if "시험성적서" in name else "json"
    if low.endswith((".xlsx", ".xls", ".xlsm")) or "spreadsheet" in str(f.get("mimeType", "")):
        return "excel"
    if low.endswith((".png", ".jpg", ".jpeg", ".pdf")):
        return "image"
    return "other"


def _child(
    parent: str, names: list[str], h: dict[str, str], folder_only: bool = True
) -> dict | None:
    kids = drive.list_children(parent, h)
    for want in names:
        for k in kids:
            if folder_only and k.get("mimeType") != drive.FOLDER_MIME:
                continue
            if drive.same_name(k.get("name"), want):
                return k
    return None


def shipper_alias(shipper_id: str) -> str:
    """화주 별칭(가명): 화면 이름 'A사(가전)'·'C사'에서 '사'와 괄호를 뺀 것. 새 화주(id S0001 등)도 드라이브 폴더를
    별칭으로 찾게(12/01). 설정을 못 읽으면 id 그대로."""
    try:
        from app.a4_settings.engine.service import get_rules

        name = str(get_rules(shipper_id).display_name or "")
    except Exception:  # noqa: BLE001
        return shipper_id
    name = re.sub(r"\(.*?\)", "", name).strip()
    return name[:-1] if name.endswith("사") and len(name) > 1 else (name or shipper_id)


def shipper_folder_name(shipper_id: str) -> str:
    """드라이브 화주 폴더 이름(12/08 팀 결정): 'A사'·'B사'·'C사' 형식 하나로 통일. 새 화주(S0001 등)는 별칭 + 사."""
    return f"{shipper_alias(shipper_id)}사"


def shipper_folder_names(shipper_id: str) -> list[str]:
    """찾는 화주 폴더 이름 목록 — \'A사\' 형식 하나뿐(12/08 통일). 호출하는 쪽 호환용으로 목록을 돌려준다."""
    return [shipper_folder_name(shipper_id)]


RECORD_RE = re.compile(r"\d{12}")


def record_key(text: str) -> str:
    """실적접수번호 칸 '202500000205 (2025.03.10)' → '202500000205'. 없으면 빈 문자열."""
    m = RECORD_RE.search(text or "")
    return m.group(0) if m else ""


def _words(text: str) -> set[str]:
    return {w for w in re.split(r"[^0-9A-Za-z가-힣]+", (text or "").upper()) if len(w) > 1}


def name_score(file_name: str, name_en: str) -> int:
    """파일 이름과 영문 제품명이 겹치는 낱말 수(순서 정하기에만 씀, 확정에 안 씀)."""
    return len(_words(re.sub(r"\.[A-Za-z0-9]+$", "", file_name)) & _words(name_en))


def search_order(shipper_id: str) -> tuple[str, str]:
    """화주 설정 '자료 폴더 검색 기준'으로 찾는 순서. 'record'면 실적번호 먼저, 그 밖('model'·None·읽기 실패)은 예전 순서."""
    try:
        from app.a4_settings.engine.service import folder_search_basis

        basis = folder_search_basis(shipper_id)
    except Exception:  # noqa: BLE001 — 설정을 못 읽어도 자료 찾기는 예전 순서로 계속
        basis = None
    return ("record", "model") if basis == "record" else ("model", "record")


def _shipper_folder(shipper_id: str, root: str, h: dict[str, str]) -> tuple[dict | None, str]:
    """화주 폴더 → (폴더|None, 못 찾은 이유). 12/09: 기업 설정 [다시 불러오기]·[폴더 열기]·[검색 확인]과 같은
    폴더를 쓴다(A4 drive_folders.pick_folder 공개 함수: 저장된 연결 우선, 없으면 A사 → A기업 → A, 여러 개면
    고르지 않음). 화주 설정을 못 읽는 등 그 함수를 쓸 수 없으면 예전처럼 'A사' 이름 하나로 찾는다."""
    kids = drive.list_children(root, h)
    try:
        from app.a4_settings.drive_folders.service import AMBIGUOUS, CONNECTED, pick_folder

        found = pick_folder(shipper_id, kids)
    except Exception:  # noqa: BLE001 — 화주 설정을 못 읽어도 자료 찾기는 예전 이름으로 계속
        found = None
    if found and found[0] == CONNECTED:
        return next(k for k in kids if str(k.get("id")) == found[2]), ""
    if found and found[0] == AMBIGUOUS:
        return None, f"화주 폴더가 여러 개라 고르지 않음({found[1]})"
    if found:
        return None, f"화주 폴더 없음({found[1].replace('·', ' 또는 ')})"
    names = shipper_folder_names(shipper_id)
    folders = [k for k in kids if k.get("mimeType") == drive.FOLDER_MIME]
    hit = next((k for want in names for k in folders if k.get("name") == want), None)
    return hit, "" if hit else f"화주 폴더 없음({' 또는 '.join(names)})"


CACHE_SECONDS = (
    600  # 한 번 찾은 자료 목록은 10분 동안 다시 드라이브에 묻지 않음(화면 품질용 값, 12/09 LSY)
)
_DOCS_CACHE: dict[tuple[str, str, str, str], tuple[float, dict]] = {}


def find_model_docs(
    shipper_id: str, model: str, record_no: str = "", name_en: str = "", fresh: bool = False
) -> dict:
    """_find_model_docs 결과를 잠깐 기억한다(행을 열 때마다 '모델 자료를 찾는 중…'이 길던 것, 12/09 LSY).
    찾은 것(ok)만 기억 — 못 찾은 결과는 폴더를 새로 올렸을 수 있어 매번 다시 본다. fresh=True면 새로 찾음.
    담당자가 고른 파일(chosen)은 매번 기억 파일에서 다시 붙인다."""
    import copy
    import time

    key = (shipper_id, model, record_no, name_en)
    hit = _DOCS_CACHE.get(key)
    if hit and not fresh and time.monotonic() - hit[0] < CACHE_SECONDS:
        out = copy.deepcopy(hit[1])
        if out.get("basis") == "record":
            from app.a3_judge.model_docs import photo_memory

            picked = photo_memory.recall(shipper_id, model)
            for f in out["files"]:
                f["chosen"] = f["id"] in picked
            out["files"].sort(key=lambda f: (not f["chosen"], -f["score"]))
        return out
    out = _find_model_docs(shipper_id, model, record_no, name_en)
    if out.get("ok"):
        _DOCS_CACHE[key] = (time.monotonic(), copy.deepcopy(out))
    return out


def _find_model_docs(shipper_id: str, model: str, record_no: str = "", name_en: str = "") -> dict:
    """{ok, reason, path, basis, files:[{id,name,kind,score,chosen}]}. 연결·폴더가 없으면 ok=False + 이유(판단은 계속).
    basis: 실제로 찾은 폴더 기준 'model'(모델명 폴더) | 'record'(실적번호 폴더). 순서는 search_order(화주 설정)."""
    out: dict = {"ok": False, "reason": "", "path": "", "basis": "model", "files": []}
    rec = record_key(record_no)
    if not model and not rec:
        out["reason"] = "모델 코드가 없어 모델 자료를 찾지 않음"
        return out
    st = drive.status()
    if not st["ok"]:
        out["reason"] = f"드라이브 미연결: {st['reason']}"
        return out
    h = google_auth.headers()
    if not h:
        out["reason"] = "드라이브 미연결: 구글 토큰 갱신 실패"
        return out

    def _search() -> tuple[dict | None, str, str, str]:
        base0 = ""
        root = get_settings().drive_inbox_folder_id
        shipper, why = _shipper_folder(shipper_id, root, h)
        if not shipper:
            return None, base0, "model", why  # 연결 폴더 기준 이유(없음·여러 개, 12/09)
        docs = _child(shipper["id"], [MODEL_DOCS_DIR], h)
        if not docs:
            return None, base0, "model", f"'{shipper['name']}/{MODEL_DOCS_DIR}' 폴더 없음"
        kids = drive.list_children(docs["id"], h)
        base = f"{shipper['name']}/{MODEL_DOCS_DIR}"

        def _model_folder() -> dict | None:
            if not model:
                return None
            return next(
                (
                    k
                    for k in kids
                    if k.get("mimeType") == drive.FOLDER_MIME
                    and same_model(str(k.get("name", "")), model)
                ),
                None,
            )

        def _rec_folder(items: list[dict]) -> dict | None:
            return next(
                (
                    k
                    for k in items
                    if k.get("mimeType") == drive.FOLDER_MIME
                    and record_key(str(k.get("name", ""))) == rec
                ),
                None,
            )

        hit, found_basis = None, "model"
        for basis in search_order(shipper_id):
            if basis == "model":
                hit = _model_folder()
                where = base
            elif rec:
                # 실적번호 폴더(자료 폴더 안, 없으면 화주 폴더 바로 아래 — 다른 화주 폴더는 보지 않는다)
                hit, where = _rec_folder(kids), base
                if not hit:  # 자료 폴더 안에 없을 때만 화주 폴더를 한 번 더 읽는다(API 호출 줄이기)
                    hit, where = _rec_folder(drive.list_children(shipper["id"], h)), shipper["name"]
            if hit:
                base, found_basis = where, basis
                break
        return hit, base, found_basis, ""

    # 한 번 찾은 폴더 위치는 기억해 두고 다음엔 바로 연다(12/08 LSY). 기억한 폴더가 없어졌으면 다시 찾는다
    from app.a3_judge.model_docs import photo_memory

    mem_key = f"{model}|{rec}"
    try:
        hit, base, basis_found, why = None, "", "model", ""
        saved = photo_memory.recall_folder(shipper_id, mem_key)
        listed: list[dict] | None = (
            None  # 기억한 폴더를 열어 본 목록 = 파일 목록(같은 호출을 두 번 하지 않음, 12/09)
        )
        if saved:
            try:
                listed = drive.list_children(saved["id"], h)
                hit, base, basis_found = (
                    {"id": saved["id"], "name": saved["name"]},
                    saved["base"],
                    saved["basis"],
                )
            except httpx.HTTPError:
                hit = None
        if not hit:
            hit, base, basis_found, why = _search()
            if why:
                out["reason"] = why
                return out
            if hit:
                photo_memory.remember_folder(
                    shipper_id,
                    mem_key,
                    {"id": hit["id"], "name": hit["name"], "base": base, "basis": basis_found},
                )
        out["basis"] = basis_found
        out["path"] = f"{base}/{hit['name'] if hit else (model or rec)}"
        if hit:  # 드라이브에서 그 폴더 열기 링크(화면에 화주명 없이 폴더만 열게, 12/07)
            out["folder_url"] = f"https://drive.google.com/drive/folders/{hit['id']}"
        if not hit:
            out["reason"] = "이 모델의 자료 폴더 없음" + (
                f"(실적번호 {rec} 폴더도 없음)" if rec else ""
            )
            return out
        names = all_names()
        raw = (
            listed
            if listed is not None and saved and hit["id"] == saved["id"]
            else drive.list_children(hit["id"], h)
        )
        raw = raw + _precise_files(raw, rec, h)
        files = [
            # 파일 이름에도 화주명이 들어갈 수 있어 가린다(목록이 없으면 이름 그대로 — 가명 폴더만 있는 경우)
            {
                "id": f["id"],
                "name": mask_text(f["name"], names) if names else f["name"],
                "kind": _kind(f),
                "score": name_score(str(f.get("name", "")), name_en),
                "chosen": False,
            }
            for f in raw
        ]
        if out["basis"] == "record":
            from app.a3_judge.model_docs import photo_memory

            picked = photo_memory.recall(shipper_id, model)
            for f in files:
                f["chosen"] = f["id"] in picked
            # 고른 것 → 낱말 많이 겹치는 것 → 나머지 순서
            files.sort(key=lambda f: (not f["chosen"], -f["score"]))
        if not raw:
            out["reason"] = (
                "실적번호 폴더가 비어 있음" if out["basis"] == "record" else "자료 폴더가 비어 있음"
            )
            return out
        originals = {f["id"]: f for f in raw}
    except httpx.HTTPError as e:
        out["reason"] = f"드라이브를 읽지 못함: {type(e).__name__}"
        return out
    for f in files:
        if f["kind"] not in ("folder", "precise"):
            _known_files[f["id"]] = originals[f["id"]]
    out.update(ok=True, files=files)
    return out


def _precise_files(raw: list[dict], rec: str, h: dict[str, str]) -> list[dict]:
    """모델 폴더 안 '정밀실적 {실적번호} (날짜)' 폴더의 파일(시험성적서 JSON 등)도 목록에 넣는다(12/10, 자료 폴더 구조).
    실적번호를 알면 그 번호 폴더만 연다(다른 실적 성적서와 섞지 않음). 한 단계만 연다."""
    out: list[dict] = []
    for f in raw:
        if _kind(f) != "precise":
            continue
        if rec and record_key(str(f.get("name", ""))) != rec:
            continue
        out += [
            k for k in drive.list_children(f["id"], h) if k.get("mimeType") != drive.FOLDER_MIME
        ]
    return out


def fetch_for_server(file_id: str) -> tuple[str, bytes] | None:
    """서버 안에서만(가리기·글자 꺼내기용) 원본을 읽는다. 목록으로 찾은 파일만. 화면·API로 그대로 내보내지 않는다.
    구글 시트(드라이브에서 바로 열리지 않고 내려받아야 하는 형식)는 엑셀로 내보내 받는다(core drive.download_doc)."""
    f = _known_files.get(file_id)
    if not f or not google_auth.headers():
        return None
    return drive.download_doc(f)
