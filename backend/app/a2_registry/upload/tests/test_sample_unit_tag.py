from app.a2_registry.upload.service import _add_sample
from app.core.schema.record import SamplePart


def test_unit_tag_kept_when_merged_into_old_sample():
    """예전 검체(실적DB, 태그 없음)와 같은 검체로 합쳐져도 성적서 숫자 태그는 남는다(12/09)."""
    out = [SamplePart(material="도자기제", part="", color="연보라")]
    new = SamplePart(
        material="도자기제",
        part="[단위 mg/L | 납 0.5 → 0.0 = 적합 | 카드뮴 0.05 → 0.00 = 적합]",
        color="연보라",
    )
    _add_sample(out, new)
    assert len(out) == 1
    assert "납 0.5 → 0.0" in out[0].part


def test_new_tag_replaces_old_tag():
    out = [SamplePart(material="도자기제", part="볼 [단위 mg/L | 납 4]", color="연보라")]
    _add_sample(
        out, SamplePart(material="도자기제", part="볼 [단위 mg/L | 납 0.5 → 0.0]", color="연보라")
    )
    assert out[0].part == "볼 [단위 mg/L | 납 0.5 → 0.0]"
