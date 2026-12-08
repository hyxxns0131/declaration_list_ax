"""현품 사진 설정: 화주별 저장·입력 검증. 가상 화주와 임시 rules 폴더·임시 DATA_DIR만 쓴다.
저장 값은 DATA_DIR/shipper_settings.json에만 가고 저장소 rules 파일은 바뀌지 않는다(팀 협의 11/30)."""

import hashlib
import shutil

import pytest

from app.a4_settings.engine.service import RULES_DIR, get_rules, rule
from app.a4_settings.shippers import overrides, service
from app.core.errors import AppError

PHOTO_KEYS = ("photo_submission_mode", "photo_color_required", "photo_color_products")


@pytest.fixture()
def photo_rules(tmp_path, monkeypatch):
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("LOCAL_DB_PATH", str(tmp_path / "test.db"))
    from app.core.config import get_settings
    from app.core.storage import local_db

    get_settings.cache_clear()
    local_db.migrate()
    path = tmp_path / "rules"
    shutil.copytree(RULES_DIR, path)
    yield path
    get_settings.cache_clear()


def _hash(p) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def test_catalog_places_photo_rules_under_required_docs(photo_rules):
    keys = [r["key"] for r in service.catalog(photo_rules)["groups"][0]["rules"]]
    i = keys.index("required_docs")
    assert keys[i + 1 : i + 4] == list(PHOTO_KEYS)


def test_shipper_photo_defaults(photo_rules):
    a = service.get_shipper("A", photo_rules)["settings"]
    b = service.get_shipper("B", photo_rules)["settings"]
    assert a["photo_submission_mode"] == "reuse"
    assert b["photo_submission_mode"] == "per_declaration"
    assert a["photo_color_required"] is False
    assert b["photo_color_required"] is True
    assert b["photo_color_products"] == ""  # 빈칸 = 대상 제품 확인 필요(전체 제품 지정이 아님)


def test_new_shipper_photo_settings_start_unset(photo_rules):
    """12/08: 새 화주는 사진 설정도 미설정(라디오 선택 없음·체크 없음·빈칸). 공통 기본값을 넣지 않는다."""
    sid = service.create_shipper("TEST000000003", "C", photo_rules)["settings"]["shipper_id"]
    out = service.get_shipper(sid, photo_rules)
    assert {k: out["settings"][k] for k in PHOTO_KEYS} == {k: None for k in PHOTO_KEYS}
    assert set(PHOTO_KEYS) <= set(out["unset_keys"])


def test_photo_settings_saved_per_shipper_and_persist(photo_rules):
    repo_before = {n: _hash(photo_rules / "shippers" / n) for n in ("A.json", "B.json")}
    a_before = service.get_shipper("A", photo_rules)["settings"]
    data = {
        "photo_submission_mode": "reuse",
        "photo_color_required": True,
        "photo_color_products": "가상 제품 / SAMPLE-100\n가상 뚜껑 / SAMPLE-200",
    }
    service.save_shipper("B", data, photo_rules)

    from app.core.config import get_settings

    get_settings.cache_clear()  # 다시 불러오기(재실행) 흉내
    got = service.get_shipper("B", photo_rules)["settings"]
    assert {k: got[k] for k in PHOTO_KEYS} == data
    assert service.get_shipper("A", photo_rules)["settings"] == a_before  # 다른 화주 영향 없음
    assert rule(get_rules("B", photo_rules), "photo_color_products") == data["photo_color_products"]
    # B.json의 photo_color_required(true)와 같은 값은 저장 값에 넣지 않는다(기준과 다른 키만)
    assert set(overrides.entry("B")["values"]) == {"photo_submission_mode", "photo_color_products"}
    assert {n: _hash(photo_rules / "shippers" / n) for n in repo_before} == repo_before

    # 체크를 꺼도 적어 둔 대상 제품은 지우지 않는다(다시 켜면 그대로 보임)
    service.save_shipper("B", {**data, "photo_color_required": False}, photo_rules)
    got = service.get_shipper("B", photo_rules)["settings"]
    assert got["photo_color_required"] is False
    assert got["photo_color_products"] == data["photo_color_products"]


def test_empty_products_allowed(photo_rules):
    data = {"photo_color_required": True, "photo_color_products": ""}
    service.save_shipper("A", data, photo_rules)
    got = service.get_shipper("A", photo_rules)["settings"]
    assert got["photo_color_required"] is True and got["photo_color_products"] == ""


@pytest.mark.parametrize(
    "data",
    [
        {"photo_submission_mode": "bad"},
        {"photo_color_required": "true"},
        {"photo_color_products": []},
        {"photo_color_products": None},
        {"photo_color_products": "x" * 2001},
    ],
)
def test_invalid_photo_settings_do_not_overwrite(photo_rules, data):
    repo_before = _hash(photo_rules / "shippers" / "B.json")
    saved_before = overrides.load()
    with pytest.raises(AppError) as error:
        service.save_shipper("B", data, photo_rules)
    assert error.value.status == 400
    assert _hash(photo_rules / "shippers" / "B.json") == repo_before
    assert overrides.load() == saved_before  # 저장 값도 바뀌지 않음
