"""가상 라벨 결과 1개 만들기 — 탭 4 라벨 모달 화면 확인용. 담당: LSY

실행 (backend 폴더에서):
  python ../docs/notes/LSY/demo/make_demo_label.py
.env의 DATA_DIR 아래 label_reads/A/RC-100.json 을 만든다(폴더도 자동 생성). 모든 값은 가상.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[4] / "backend"))

from app.a3_judge.label_read.store import StoredLabel, _path, save  # noqa: E402

item = StoredLabel(
    model="RC-100",
    model_confirmed=True,
    material_text="내솥: 알루미늄(불소수지 코팅), 뚜껑: 폴리프로필렌, 패킹: 실리콘",
    code_names=["금속제(불소수지도장)", "폴리프로필렌"],
    unknown=["실리콘"],
    terms=[
        {"raw": "알루미늄(불소수지 코팅)", "code_name": "금속제(불소수지도장)", "how": "가상 예시"},
        {"raw": "폴리프로필렌", "code_name": "폴리프로필렌", "how": "가상 예시"},
        {"raw": "실리콘", "code_name": None, "how": "가상 예시"},
    ],
    source="가상_라벨.png",
    read_at="2026-11-30T10:00:00",
    notes=["가상 데이터로 화면 확인용"],
)
save("A", item)
print("만듦:", _path("A", "RC-100"))
