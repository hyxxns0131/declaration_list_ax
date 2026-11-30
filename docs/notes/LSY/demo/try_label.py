"""라벨 읽기 시험(내 PC, Windows). 파일 1개를 읽어 쓰는 항목만 찍는다. 담당: LSY

실행 (backend 폴더에서):  python ../docs/notes/LSY/demo/try_label.py "라벨파일.xlsx"
- 파일은 PC 안에서만 읽는다. 드라이브·AI·Supabase로 보내지 않는다.
- 찍는 것: 모델명·제품명·재질·제조자·제조국, 버린 화주 정보 항목 수, 모르는 항목 '이름'(값 없음).
  OCR 전체 글자·수입판매자·고객센터·인증번호 값은 찍지 않는다(화면 노출 금지, 담당자 요청 11/30).
- 화주명 목록(data/mask_names.json)이 있으면 남기는 값도 가린다.
- --model 모델코드: 이 라벨의 모델(모델 폴더 이름). 라벨 글자 안에 있으면 모델명으로 확인. 없으면 파일 이름에서 추측.
- --show-lines: OCR이 읽은 줄을 그대로 찍는다(규칙 맞추기용). **인터넷 예시 파일에만** 쓰고 실제 화주 파일에는 쓰지 않는다.
"""

import os
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[4] / "backend"
os.chdir(BACKEND)
sys.path.insert(0, str(BACKEND))

from app.a3_judge.label_read.fields import parse_fields  # noqa: E402
from app.a3_judge.label_read.material_map import map_label_materials  # noqa: E402
from app.a3_judge.label_read.service import read_label_lines  # noqa: E402
from app.a3_judge.material.codes import load_aliases, load_known_names  # noqa: E402


def main() -> None:
    if len(sys.argv) < 2:
        raise SystemExit('사용: python ../docs/notes/LSY/demo/try_label.py "라벨파일.xlsx|pdf|png"')
    args = sys.argv[1:]
    show = "--show-lines" in args
    model = args[args.index("--model") + 1] if "--model" in args else ""
    skip = {"--show-lines", "--model", model}
    path = Path(next(a for a in args if a not in skip))
    model = model or path.stem.split()[0]
    lines, _src, notes = read_label_lines([(path.name, path.read_bytes())])
    for n in notes:
        print("메모:", n)
    if not lines:
        print("라벨로 보이는 글자를 찾지 못함")
        return
    f = parse_fields(lines, expect_model=model)
    print("읽은 줄 수:", len(lines))
    if show:
        print("--- 읽은 줄(예시 파일 전용) ---")
        for i, ln in enumerate(lines, 1):
            print(f"{i:2d}: {ln}")
        print("---")
    for label, value in (
        ("모델명", f.model),
        ("제품명", f.product_name),
        ("종류", f.kind),
        ("재질", f.material),
        ("제조자", f.maker),
        ("제조국", f.origin),
    ):
        print(f"{label}: {value or '(못 찾음)'}")
    known = load_known_names()
    if not known:
        print("재질 코드명 목록을 못 읽음(Supabase 연결 확인) — 재질 맞추기 건너뜀")
    else:
        m = map_label_materials(f.material, known, load_aliases())
        for term in m.terms:
            print(f"  재질 '{term.raw}' → {term.code_name or '(못 맞춤)'}  [{term.how}]")
        print("재질 칸에 쓸 코드명:", ", ".join(m.code_names) or "없음")
    print(
        "모델 확인:",
        "라벨 글자에서 찾음" if f.model_confirmed else f"라벨 글자에서 {model} 못 찾음",
    )
    print("버린 화주 정보 항목:", f.dropped, "개")
    print("모르는 항목 이름:", ", ".join(f.unknown_items) or "없음")


if __name__ == "__main__":
    main()
