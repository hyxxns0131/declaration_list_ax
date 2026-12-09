"""라벨 파일 OCR 결과를 PC 화면에만 찍어 보는 확인 스크립트(읽기만, 12/09 LSY).

왜: '라벨로 보이는 글자를 찾지 못함'일 때 OCR이 어떤 줄을 읽었는지 봐야 규칙을 고칠 수 있다.
쓰는 법(Windows PC, backend 폴더에서):
    python scripts/check_label_ocr.py "내려받은 라벨 파일.xlsx"
출력: 사진마다 라벨 점수와 OCR 글자 줄. 화주명은 화주명 목록(mask_names.json)으로 가린다.
결과는 파일로 남기지 않고, 외부로 보내지 않는다. 화면 내용을 공유할 때는 화주 정보가 없는지 꼭 확인.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.a3_judge.label_read.fields import label_score, split_items  # noqa: E402
from app.a3_judge.label_read.media import extract_media  # noqa: E402
from app.a3_judge.label_read.ocr import (  # noqa: E402
    FINE_GRID,
    LAST_ANGLE,
    TILE_GRID,
    read_lines,
    tiles,
)
from app.a3_judge.label_read.service import GOOD_LABEL  # noqa: E402
from app.core.masking import all_names, mask_text  # noqa: E402


def main(path: str) -> None:
    p = Path(path)
    m = extract_media(p.name, p.read_bytes())
    names = all_names()
    groups = [("칸 글자", m.texts)] if m.texts else []
    for i, img in enumerate(m.images, 1):
        lines = read_lines(img)
        if lines is None:
            print(f"사진 {i}: OCR 실패(Windows OCR 필요)")
            continue
        angle = LAST_ANGLE["value"]
        from io import BytesIO

        from PIL import Image

        with Image.open(BytesIO(img)) as im:
            size = f"{im.width}x{im.height}"
        groups.append((f"사진 {i} (크기 {size}, 고른 각도 {angle}°)", lines))
        if label_score(lines) < GOOD_LABEL:  # 프로그램과 같이: 항목이 모자라면 2×2 → 3×3 조각
            done = False
            for grid in (TILE_GRID, FINE_GRID):
                for j, part in enumerate(tiles(img, grid)):
                    got = read_lines(part, rotate=False, angle0=angle) or []
                    groups.append((f"사진 {i} 조각 {grid}x{grid}-{j}", got))
                    if label_score(got) >= GOOD_LABEL:
                        done = True
                        break
                if done:
                    break
    for title, lines in groups:
        print(f"\n===== {title}: {len(lines)}줄, 라벨 점수 {label_score(lines)} =====")
        for line in lines:
            shown = mask_text(line, names) if names else line
            items = split_items(line)
            print(f"  {shown}" + (f"    ← 항목 {[n for n, _ in items]}" if items else ""))


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print(__doc__)
        sys.exit(1)
    main(sys.argv[1])
