"""재질 판단 근거 순서(material_source_order): 화면에서 누른 순서 그대로 저장·다시 불러오기, 일부만 고르기, 초기화.
임시 rules 폴더·임시 DATA_DIR만 쓴다. 저장소 rules 파일은 바뀌지 않는다."""

import hashlib
import shutil

import pytest

from app.a4_settings.engine.service import RULES_DIR, get_rules
from app.a4_settings.shippers import overrides, service
from app.core.errors import AppError

KEY = "material_source_order"


@pytest.fixture()
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("LOCAL_DB_PATH", str(tmp_path / "t.db"))
    from app.core.config import get_settings
    from app.core.storage import local_db

    get_settings.cache_clear()
    local_db.migrate()
    d = tmp_path / "rules"
    shutil.copytree(RULES_DIR, d)
    yield d
    get_settings.cache_clear()


def _options(env) -> list[str]:
    idx = service.rule_index(service.catalog(env))
    return [str(o["value"]) for o in idx[KEY]["options"]]


def test_catalog_options_match_default_order(env):
    # 화면 버튼은 catalog 항목을 쓰고, 비웠을 때 안내하는 기본 순서도 이 순서다
    assert _options(env) == service.default(env)[KEY]


@pytest.mark.parametrize(
    "order",
    [
        ["TEST_REPORT", "HISTORY", "PHOTO", "IMPORT_DECL"],  # 누른 순서 그대로
        ["IMPORT_DECL", "HISTORY"],  # 일부만(나머지는 재질 판단에 쓰지 않음)
        [],  # 순서 초기화(A3는 기본 순서를 씀)
    ],
)
def test_order_saved_and_reloaded(env, order):
    repo_before = hashlib.sha256((env / "shippers" / "A.json").read_bytes()).hexdigest()
    service.save_shipper("A", {KEY: order}, env)
    from app.core.config import get_settings

    get_settings.cache_clear()  # 다시 불러오기(재실행) 흉내
    assert service.get_shipper("A", env)["settings"][KEY] == order
    assert get_rules("A", env).model_dump()[KEY] == order
    assert hashlib.sha256((env / "shippers" / "A.json").read_bytes()).hexdigest() == repo_before


def test_back_to_default_removes_saved_value(env):
    service.save_shipper("A", {KEY: ["PHOTO", "HISTORY"]}, env)
    service.save_shipper("A", {KEY: _options(env)}, env)
    assert KEY not in overrides.entry("A")["values"]


@pytest.mark.parametrize("bad", [["NOPE"], "HISTORY", None])
def test_invalid_order_rejected(env, bad):
    with pytest.raises(AppError) as e:
        service.save_shipper("A", {KEY: bad}, env)
    assert e.value.status == 400
    assert overrides.entry("A") is None
