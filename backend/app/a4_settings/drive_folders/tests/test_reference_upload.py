import hashlib
from json import dumps, loads
from types import SimpleNamespace

import httpx
import pytest

from app.a3_judge.model_docs import service as search
from app.a4_settings.drive_folders import reference_upload as refs
from app.a4_settings.folder_search_check import service as check
from app.core.errors import AppError
from app.core.storage import drive

R1, R2, R3 = "202600000001", "202600000002", "202600000003"
D1, D2, D3 = "2026-12-01", "2026-11-02", "2026-10-03"
DIR = f"C사/{refs.MODEL_DOCS_DIR}"


@pytest.fixture
def local_drive(monkeypatch):
    state = SimpleNamespace(
        basis="model", posts=0, fail_first_copy=False, tree={"c": []}, reg=refs.Registry()
    )
    monkeypatch.setattr(refs, "folder_search_basis", lambda sid: state.basis)
    monkeypatch.setattr(refs, "registry", lambda sid: state.reg)
    monkeypatch.setattr(refs.folders, "_headers", dict)
    monkeypatch.setattr(refs.folders, "write_target", lambda sid, headers: ("c", "C사"))
    state.tree["inbox"] = [{"id": "c", "name": "C사", "mimeType": drive.FOLDER_MIME}]
    monkeypatch.setattr(drive, "list_children", lambda parent, headers: state.tree[parent])
    monkeypatch.setattr(drive, "status", lambda: {"ok": True})
    monkeypatch.setattr(search.google_auth, "headers", lambda: {"Authorization": "mock"})
    monkeypatch.setattr(
        search, "get_settings", lambda: SimpleNamespace(drive_inbox_folder_id="inbox")
    )
    monkeypatch.setattr(search, "search_order", lambda sid: (state.basis,))
    monkeypatch.setattr(check, "get_settings", search.get_settings)
    monkeypatch.setattr(check, "folder_search_basis", lambda sid: state.basis)
    connected = (refs.folders.CONNECTED, "C사", "c")
    monkeypatch.setattr(refs.folders, "pick_folder", lambda *args: connected)
    monkeypatch.setattr(refs.folders, "resolve", lambda *args: connected)

    def get(method, url, *, params, **kwargs):
        parent = params["q"].split("'")[1]
        return httpx.Response(
            200, json={"files": state.tree[parent]}, request=httpx.Request(method, url)
        )

    def post(url, *, json=None, files=None, **kwargs):
        state.posts += 1
        fid = str(state.posts)
        if json:
            state.tree[fid] = []
            parent = json["parents"][0]
            item = {"id": fid, "name": json["name"], "mimeType": json["mimeType"]}
        else:
            meta = loads(files["metadata"][1])
            parent = meta["parents"][0]
            item = {
                "id": fid,
                "name": meta["name"],
                "mimeType": files["file"][2],
                "sha256Checksum": hashlib.sha256(files["file"][1]).hexdigest(),
            }
        state.tree[parent].append(item)
        if files and state.fail_first_copy:
            state.fail_first_copy = False
            raise httpx.ReadTimeout("response lost")
        return httpx.Response(200, request=httpx.Request("POST", url))

    monkeypatch.setattr(drive, "google_request", get)
    monkeypatch.setattr(httpx, "post", post)
    return state


def decl(rec: str, *models: str, accepted: str = "") -> dict:
    """기존 도구 형식(kind + data) 수입신고서."""
    return {
        "kind": "수입신고서",
        "model": models[0] if len(models) == 1 else "",
        "data": {"receipt_no": rec, "accepted_date": accepted or None},
    }


def report(rec: str, *models: str, approval: str = "") -> dict:
    return {
        "kind": "시험성적서",
        "data": {
            "receipt_no": rec,
            "approval_date": approval or None,
            "samples": [],
            "models": list(models),
        },
    }


def item(name: str, content: object = b"TEST", **pick) -> tuple[dict, bytes]:
    data = dumps(content, ensure_ascii=False).encode() if isinstance(content, dict) else content
    got = {"name": name, **pick}
    if name.endswith(".json"):
        got["text"] = data.decode()
    return got, data


def run(pairs: list[tuple[dict, bytes]], *, save: bool = True) -> tuple[dict, dict | None]:
    """화면과 같은 순서: 자동 분류 → 미리보기 → 확인 필요가 아닌 파일만 보내되 목록 전체(근거)는 같이 보낸다."""
    items = [i for i, _ in pairs]
    first = refs.classify_only("C-test", items)
    ok = {f["name"] for f in first["files"] if f["status"] != "need_check"}
    items = [{**i, "send": i["name"] in ok} for i in items]
    preview = refs.plan("C-test", items)
    if not save:
        return preview, None
    saved = refs.plan(
        "C-test",
        [{k: v for k, v in i.items() if not (k == "text" and i["send"])} for i in items],
        key=preview["key"],
        payloads={i["name"]: d for i, d in pairs if i["name"] in ok},
    )
    return preview, saved


def by_name(out: dict) -> dict[str, dict]:
    return {f["name"]: f for f in out["files"]}


def paths(f: dict) -> list[str]:
    return [t["path"].removeprefix(DIR + "/") for t in f["targets"]]


def ops(out: dict) -> tuple[int, int, int, int]:
    return out["saved"], out["already"], out["failed"], out["skipped"]


def test_model_basis_one_model_two_records_each_precise_folder(local_drive):
    pairs = [
        item(f"{R1} 수입신고서.json", decl(R1, "M-01", accepted=D1)),
        item(f"{R1} 시험성적서.json", report(R1, "M-01", approval=D1)),
        item(f"{R2} 시험성적서.json", report(R2, "M-01", approval=D2)),
        item("M-01.xlsx"),
    ]
    preview, saved = run(pairs)
    f = by_name(preview)
    assert paths(f[f"{R1} 수입신고서.json"]) == [f"M-01/{R1} 수입신고서.json"]
    assert paths(f[f"{R1} 시험성적서.json"]) == [f"M-01/정밀실적 {R1} ({D1})/{R1} 시험성적서.json"]
    assert paths(f[f"{R2} 시험성적서.json"]) == [f"M-01/정밀실적 {R2} ({D2})/{R2} 시험성적서.json"]
    assert paths(f["M-01.xlsx"]) == ["M-01/M-01.xlsx"]
    assert "모델 M-01: JSON 내용" in f[f"{R2} 시험성적서.json"]["evidence"]
    assert [b["label"] for b in preview["bundles"]] == ["M-01"]
    assert (preview["file_count"], preview["targets"], preview["need_check"]) == (4, 4, 0)
    assert ops(saved) == (4, 0, 0, 0)
    assert local_drive.posts == 4 + 4  # 파일 4 + 폴더 4(현품사진…, M-01, 정밀실적 2)


def test_two_models_and_multi_model_report_copies_per_model(local_drive):
    """시험성적서 하나가 모델 2개 → 모델마다 정밀실적 폴더에 사본(파일 수 ≠ 배치 작업 수)."""
    pairs = [
        item("RC-1 수입신고서.json", decl(R1, "RC-1", accepted=D1)),
        item("RC-2 수입신고서.json", decl(R2, "RC-2", accepted=D2)),
        item(f"{R3} 시험성적서.json", report(R3, "RC-1", "RC-2", approval=D3)),
        item("RC-2.xlsx"),
        item("RC-1 라벨.jpg"),
    ]
    preview, saved = run(pairs)
    f = by_name(preview)
    assert paths(f["RC-1 수입신고서.json"]) == [
        f"RC-1/{R1} 수입신고서.json"
    ]  # 사본 이름 = 실적번호 규칙
    assert paths(f[f"{R3} 시험성적서.json"]) == [
        f"RC-1/정밀실적 {R3} ({D3})/{R3} 시험성적서.json",
        f"RC-2/정밀실적 {R3} ({D3})/{R3} 시험성적서.json",
    ]
    assert paths(f["RC-1 라벨.jpg"]) == ["RC-1/RC-1 라벨.jpg"]
    assert [b["label"] for b in preview["bundles"]] == ["RC-1", "RC-2"]
    assert (preview["file_count"], preview["targets"]) == (5, 6)
    assert ops(saved) == (6, 0, 0, 0)
    assert saved["files_by_status"]["saved"] == 5
    _, again = run(pairs)
    assert ops(again) == (0, 6, 0, 0)  # 같은 내용 → 이미 배치됨


def test_record_basis_several_bundles_and_mixed_types(local_drive):
    local_drive.basis = "record"
    pairs = [
        item(f"{R1} 수입신고서.json", decl(R1, "RC-1")),
        item(f"{R1} 시험성적서.json", report(R1, "RC-1")),
        item(f"{R2} 수입신고서.json", decl(R2, "RC-2")),
        item(f"제품사진 {R1}.png"),
        item("RC-2 설명서.pdf"),  # 같이 고른 JSON: RC-2 → R2
        item("RC-2.xlsx"),
        item("모르는 사진.jpg"),
    ]
    preview, saved = run(pairs)
    f = by_name(preview)
    assert paths(f[f"제품사진 {R1}.png"]) == [f"{R1}/제품사진 {R1}.png"]
    assert paths(f["RC-2 설명서.pdf"]) == [f"{R2}/RC-2 설명서.pdf"]
    assert any("같이 고른 JSON(모델 RC-2 → 실적)" in e for e in f["RC-2 설명서.pdf"]["evidence"])
    assert paths(f["RC-2.xlsx"]) == [f"{R2}/RC-2.xlsx"]
    assert f["모르는 사진.jpg"]["status"] == "need_check"
    assert "소속을 알 수 없음" in f["모르는 사진.jpg"]["reason"]
    assert [b["label"] for b in preview["bundles"]] == [R1, R2]
    assert (preview["file_count"], preview["need_check"], preview["targets"]) == (7, 1, 6)
    assert ops(saved) == (6, 0, 0, 0)
    # 담당자가 소속을 지정하면 그 파일만 다시
    fixed, done = run([item("모르는 사진.jpg", record=R2)])
    assert paths(fixed["files"][0]) == [f"{R2}/모르는 사진.jpg"]
    assert "실적번호 202600000002: 담당자 지정" in fixed["files"][0]["evidence"]
    assert ops(done) == (1, 0, 0, 0)


def test_conflicts_mark_only_that_file_and_no_guessing(local_drive):
    local_drive.reg = refs.Registry(other_records={"202699999999"})
    pairs = [
        item(f"{R2} 수입신고서.json", decl(R1, "RC-1")),  # 이름 R2 ↔ 내용 R1
        item(
            "RC-9 수입신고서.json", decl(R1, "RC-1")
        ),  # 이름 모델 RC-9 ↔ 내용 RC-1 (RC-9는 xlsx로 아는 모델)
        item("RC-9.xlsx"),
        item(f"{R3} 시험성적서.json", report(R3, "RC-1")),  # 승인일 근거 없음
        item("RC-1 RC-9 사진.png"),  # 모델 2개
        item("202699999999 수입신고서.json", decl("202699999999", "RC-1")),  # 다른 화주 실적
        item("깨진.json", b"{not json"),
        item("메모.txt"),
    ]
    preview, saved = run(pairs)
    f = by_name(preview)
    assert "실적번호 근거가 서로 다름" in f[f"{R2} 수입신고서.json"]["reason"]
    assert "모델 근거가 서로 다름" in f["RC-9 수입신고서.json"]["reason"]
    assert "승인일 확인 필요" in f[f"{R3} 시험성적서.json"]["reason"]
    assert "모델이 여러 개" in f["RC-1 RC-9 사진.png"]["reason"]
    assert "다른 화주에 등록된 실적번호" in f["202699999999 수입신고서.json"]["reason"]
    assert "읽지 못함" in f["깨진.json"]["reason"]
    assert "지원하지 않는 형식" in f["메모.txt"]["reason"]
    assert preview["need_check"] == 7 and all(
        not x["targets"] for x in preview["files"] if x["status"] == "need_check"
    )
    assert ops(saved) == (1, 0, 0, 0)  # 문제없는 RC-9.xlsx만
    # 지정: JSON 내용과 같은 값이면 받고, 다르면 받지 않는다
    ok, _ = run([item(f"{R2} 수입신고서.json", decl(R1, "RC-1"), record=R1)], save=False)
    assert ok["files"][0]["status"] == "planned"
    bad, _ = run([item(f"{R2} 수입신고서.json", decl(R1, "RC-1"), record=R2)], save=False)
    assert "JSON 내용" in bad["files"][0]["reason"]
    bad_model, _ = run([item("x 수입신고서.json", decl(R1, "RC-1"), models=["RC-2"])], save=False)
    assert "JSON 내용(RC-1)에 없음" in bad_model["files"][0]["reason"]


def test_approval_date_only_from_originals_per_record(local_drive):
    """승인일 입력칸 없음(12/10 HS): 원본 날짜 있음·없음·충돌·여러 실적. 미확정 파일만 빼고 나머지는 경로·저장."""
    pairs = [
        item(f"{R1} 시험성적서.json", report(R1, "RC-1", approval=D1)),  # 있음(JSON)
        item("RC-1 수입신고서.json", decl(R2, "RC-1", accepted=D2)),
        item(
            f"{R2} 시험성적서.json", report(R2, "RC-1")
        ),  # 없음 → 같이 고른 수입신고서 accepted_date
        item(f"{R3} 시험성적서.json", report(R3, "RC-1")),  # 없음 → 확인 필요
        item("RC-2 수입신고서.json", decl("202600000004", "RC-2", accepted=D1)),
        item("202600000004 시험성적서.json", report("202600000004", "RC-2", approval=D3)),  # 충돌
        item("RC-1.xlsx"),
    ]
    preview, saved = run(pairs)
    f = by_name(preview)
    assert paths(f[f"{R1} 시험성적서.json"]) == [f"RC-1/정밀실적 {R1} ({D1})/{R1} 시험성적서.json"]
    assert paths(f[f"{R2} 시험성적서.json"]) == [f"RC-1/정밀실적 {R2} ({D2})/{R2} 시험성적서.json"]
    assert (
        f"승인일 {D2}: 같이 고른 수입신고서 accepted_date" in f[f"{R2} 시험성적서.json"]["evidence"]
    )
    assert f[f"{R3} 시험성적서.json"]["status"] == "need_check"
    assert "승인일 확인 필요" in f[f"{R3} 시험성적서.json"]["reason"]
    clash = f["202600000004 시험성적서.json"]
    assert (
        clash["status"] == "need_check"
        and "승인일 확인 필요: 원본 날짜가 서로 다름" in clash["reason"]
    )
    assert preview["need_check"] == 2  # 나머지 5개는 경로가 보이고 저장된다
    assert ops(saved) == (5, 0, 0, 0)
    # 화면에서 날짜를 보내도 쓰지 않는다(입력칸 없음, 백엔드도 받지 않음)
    forced, _ = run([item(f"{R3} 시험성적서.json", report(R3, "RC-1"), approved=D3)], save=False)
    assert forced["files"][0]["status"] == "need_check" and not forced["files"][0]["targets"]
    # 실적번호 기준은 날짜가 폴더 이름에 없어 날짜 없이도 배치
    local_drive.basis = "record"
    rec, _ = run([item(f"{R3} 시험성적서.json", report(R3, "RC-1"))], save=False)
    assert paths(rec["files"][0]) == [f"{R3}/{R3} 시험성적서.json"]


def test_registry_and_batch_evidence_fill_only_missing_and_disagreement_stops(local_drive):
    local_drive.reg = refs.Registry(record_models={R1: {"RC-1", "RC-3"}}, record_dates={R1: D1})
    pairs = [item(f"{R1} 시험성적서.json", {"receipt_no": R1})]  # 모델·날짜 없는 JSON → 등록 정보
    preview, _ = run(pairs, save=False)
    f = preview["files"][0]
    assert paths(f) == [
        f"RC-1/정밀실적 {R1} ({D1})/{R1} 시험성적서.json",
        f"RC-3/정밀실적 {R1} ({D1})/{R1} 시험성적서.json",
    ]
    assert "모델 RC-1, RC-3: 등록 정보(실적 → 모델)" in f["evidence"]
    assert f"승인일 {D1}: 등록된 실적 승인일" in f["evidence"]  # 원본 JSON에 없을 때만
    # 같이 고른 수입신고서 신고수리일이 등록 승인일과 다르면 고르지 않는다
    mixed, _ = run(
        pairs + [item("RC-1 수입신고서.json", decl(R1, "RC-1", accepted=D2))], save=False
    )
    assert (
        "승인일 확인 필요: 원본 날짜가 서로 다름"
        in by_name(mixed)[f"{R1} 시험성적서.json"]["reason"]
    )


def test_same_destination_name_from_two_files_is_held(local_drive):
    local_drive.basis = "record"
    pairs = [
        item("RC-1 수입신고서.json", decl(R1, "RC-1")),
        item("RC-2 수입신고서.json", decl(R1, "RC-2")),  # 둘 다 R1/202600000001 수입신고서.json
    ]
    preview, _ = run(pairs, save=False)
    assert [f["status"] for f in preview["files"]] == ["need_check", "need_check"]
    assert "같은 자리에 같은 이름" in preview["files"][0]["reason"]


def test_retry_after_lost_response_and_no_overwrite(local_drive):
    local_drive.fail_first_copy = True
    pairs = [item("M-01.xlsx", b"TEST"), item(f"{R1} 수입신고서.json", decl(R1, "M-01"))]
    _, lost = run(pairs)
    assert ops(lost) == (0, 0, 1, 1)
    assert [f["status"] for f in lost["files"]] == ["failed", "skipped"]
    assert "응답을 받지 못함" in lost["files"][0]["reason"]
    _, saved = run(pairs)
    assert ops(saved) == (1, 1, 0, 0)
    before = local_drive.posts
    _, clash = run([item("M-01.xlsx", b"different")])
    assert ops(clash) == (0, 0, 1, 0)
    assert clash["files"][0]["targets"][0]["reason"] == refs.CONFLICT_REASON
    assert local_drive.posts == before  # 덮어쓰지 않음


def test_drive_error_stops_rest_unprocessed_then_retry_only_failed(local_drive, monkeypatch):
    pairs = [
        item(f"{R1} 수입신고서.json", decl(R1, "M-01")),
        item("M-01.xlsx"),
        item(f"{R1} 시험성적서.json", report(R1, "M-01", "M-02", approval=D1)),
    ]
    real = refs._upload
    calls = {"n": 0}

    def flaky(parent, name, data, headers):
        calls["n"] += 1
        if calls["n"] == 2:
            raise httpx.HTTPStatusError(
                "503", request=httpx.Request("POST", "http://x"), response=httpx.Response(503)
            )
        return real(parent, name, data, headers)

    monkeypatch.setattr(refs, "_upload", flaky)
    preview, out = run(pairs)
    assert preview["targets"] == 4
    assert ops(out) == (1, 0, 1, 2)
    f = by_name(out)
    assert f["M-01.xlsx"]["status"] == "failed" and f["M-01.xlsx"]["reason"] == "Drive 오류(503)"
    assert f[f"{R1} 시험성적서.json"]["status"] == "skipped"
    assert out["files_by_status"] == {
        "saved": 1,
        "already": 0,
        "failed": 1,
        "skipped": 1,
        "need_check": 0,
    }
    assert refs.progress("C-test", preview["key"]) == {"total": 4, "done": 2, "running": False}
    _, retry = run(pairs[1:])  # 실패·미처리 파일만 다시
    assert ops(retry) == (3, 0, 0, 0)


def test_progress_reports_real_count_while_saving(local_drive, monkeypatch):
    pairs = [item(f"{R1} 수입신고서.json", decl(R1, "M-01")), item("M-01.xlsx")]
    preview, _ = run(pairs, save=False)
    assert refs.progress("C-test", preview["key"]) == {"total": 0, "done": 0, "running": False}
    seen = []
    real = refs._upload

    def spy(parent, name, data, headers):
        seen.append(refs.progress("C-test", preview["key"]))
        return real(parent, name, data, headers)

    monkeypatch.setattr(refs, "_upload", spy)
    run(pairs)
    assert seen == [
        {"total": 2, "done": 0, "running": True},
        {"total": 2, "done": 1, "running": True},
    ]


def test_changed_plan_rejected_and_classify_has_no_drive(local_drive):
    pairs = [item("M-01.xlsx")]
    preview, _ = run(pairs, save=False)
    with pytest.raises(AppError, match="배치 경로가 바뀌었습니다"):
        refs.plan(
            "C-test",
            [{"name": "M-01.xlsx", "models": ["M-02"]}],
            key=preview["key"],
            payloads={"M-01.xlsx": b"TEST"},
        )
    posts = local_drive.posts
    out = refs.classify_only("C-test", [{"name": "M-01.xlsx"}])
    assert out["files"][0]["targets"][0]["path"] == f"{refs.MODEL_DOCS_DIR}/M-01/M-01.xlsx"
    assert local_drive.posts == posts


@pytest.mark.parametrize("basis", ["model", "record"])
def test_after_placement_search_check_and_judge_search_find_files(local_drive, basis):
    local_drive.basis = basis
    pairs = [
        item(f"{R1} 수입신고서.json", decl(R1, "M-01")),
        item(f"{R1} 시험성적서.json", report(R1, "M-01", approval=D1)),
        item("M-01.xlsx"),
        item(f"제품 {R1}.png") if basis == "record" else item("M-01 라벨.png"),
    ]
    _, saved = run(pairs)
    assert ops(saved) == (4, 0, 0, 0)
    before = local_drive.posts
    assert check.check("C-test")["ok"]
    found = search.find_model_docs("C-test", "M-01", R1, fresh=True)
    kinds = {f["kind"] for f in found["files"]}
    assert {"import_decl", "test_report"} <= kinds
    assert local_drive.posts == before  # 검색은 읽기만


def test_unsupported_json_shape_held_with_reason_and_supported_shape_placed(local_drive):
    """record_no·document_type 형식(지원 안 함)은 그 파일만 확인 필요(원인 안내, 이름의 번호로 대신하지 않음).
    같은 내용을 지원 형식(kind + data.receipt_no)으로 만든 TEST 파일은 정상 분류·배치."""
    dummy = {
        "document_type": "수입신고서",
        "model": "TEST-RC-100",
        "record_no": "202300009901",
        "accepted_date": "2023-04-25",
    }
    fixed = {
        "kind": "수입신고서",
        "model": "TEST-RC-100",
        "data": {"receipt_no": "202300009901", "accepted_date": "2023-04-25"},
    }
    bad, _ = run(
        [item("202300009901 수입신고서.json", dummy), item("TEST-RC-100.xlsx")], save=False
    )
    f = by_name(bad)
    assert f["202300009901 수입신고서.json"]["status"] == "need_check"
    reason = f["202300009901 수입신고서.json"]["reason"]
    assert "receipt_no가 없음" in reason and "record_no" in reason
    assert f["TEST-RC-100.xlsx"]["status"] == "planned"  # 다른 파일은 막지 않음
    good, saved = run([item("202300009901 수입신고서.json", fixed), item("TEST-RC-100.xlsx")])
    assert [paths(x) for x in good["files"]] == [
        ["TEST-RC-100/202300009901 수입신고서.json"],
        ["TEST-RC-100/TEST-RC-100.xlsx"],
    ]
    assert ops(saved) == (2, 0, 0, 0)
