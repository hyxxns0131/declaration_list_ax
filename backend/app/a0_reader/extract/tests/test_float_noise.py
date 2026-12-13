"""엑셀 수식 칸의 소수 찌꺼기 정리(12/11 SAMC 회의: S열 235484.99999999997)."""

from app.a0_reader.extract.grid_parse import to_float


def test_formula_float_noise_rounded():
    assert to_float(261.65 * 900) == 235485.0
    assert to_float(0.1 + 0.2) == 0.3
    assert to_float(4.3) == 4.3
    assert to_float("1,234.50") == 1234.5
