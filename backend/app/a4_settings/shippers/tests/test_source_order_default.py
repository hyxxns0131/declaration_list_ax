"""재질 판단 근거 순서 [기본 순서로 돌아가기]의 기준 = 선택 화주의 저장소 기본(12/08). 담당: JUJ

get_shipper가 settings(화면 저장 값 포함)와 따로 shipper_default(default.json + 저장소 화주 파일, 화면 저장 값 제외)를 준다.
가상 화주(A사·B사), 임시 rules 폴더·임시 DATA_DIR만(conftest 격리).
"""

import json
import shutil

import pytest

from app.a4_settings.engine import service as engine
from app.a4_settings.engine.service import RULES_DIR
from app.a4_settings.shippers import service

KEY = "material_source_order"


@pytest.fixture()
def rules(tmp_path):
    path = tmp_path / "rules"
    shutil.copytree(RULES_DIR, path)
    return path


@pytest.mark.parametrize("sid", ["A", "B"])
def test_shipper_default_is_repo_order(rules, sid):
    out = service.get_shipper(sid, rules)
    assert out["shipper_default"][KEY] == service.default(rules)[KEY]


@pytest.mark.parametrize("sid", ["A", "B"])
def test_saved_order_does_not_change_shipper_default(rules, sid):
    v = dict(service.get_shipper(sid, rules)["settings"])
    new = ["TEST_REPORT", "HISTORY", "PHOTO", "IMPORT_DECL"]
    v[KEY] = new
    service.save_shipper_tracked(sid, v, rules)
    out = service.get_shipper(sid, rules)
    assert out["settings"][KEY] == new  # 저장·재조회 후 순서 유지
    assert engine.get_rules(sid, rules).material_source_order == new  # 판단에 가는 값과 같음
    assert out["shipper_default"][KEY] == service.default(rules)[KEY]  # 기본은 그대로


def test_shipper_file_order_wins_and_is_not_padded(rules):
    """저장소 화주 파일에 순서가 있으면 그것이 기본. 빠진 자료를 채워 넣지 않는다."""
    p = rules / "shippers" / "B.json"
    data = json.loads(p.read_text(encoding="utf-8"))
    data[KEY] = ["IMPORT_DECL", "HISTORY"]
    p.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    assert service.get_shipper("B", rules)["shipper_default"][KEY] == ["IMPORT_DECL", "HISTORY"]
    assert service.get_shipper("A", rules)["shipper_default"][KEY] == service.default(rules)[KEY]
