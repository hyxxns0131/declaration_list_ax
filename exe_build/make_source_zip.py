"""전달용 소스코드 zip 만들기. Git에 올라간 파일만 담고 아래 목록은 뺀다.

python exe_build/make_source_zip.py <저장할 폴더>
"""

import sys
import zipfile
from pathlib import Path

from build import ROOT, clean_env_example, tracked

NAME = "검역리스트_소스코드"
SKIP_DIRS = ("samples/", "supabase/", "docs/", "backend/scripts/")
KEEP = {"backend/scripts/google_login.py"}
OUR_DB = "rbmwdhhsbalesliagrso"  # 우리 팀 Supabase 프로젝트 이름


def wanted(rel: str) -> bool:
    return rel in KEEP or not rel.startswith(SKIP_DIRS)


def main(out_dir: str) -> None:
    out = Path(out_dir) / f"{NAME}.zip"
    env = clean_env_example()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for p in tracked("."):
            rel = p.relative_to(ROOT).as_posix()
            if not wanted(rel) or rel in {".env.example", "exe_build/make_source_zip.py"}:
                continue
            data = p.read_bytes()
            if p.suffix == ".md":
                data = data.replace(OUR_DB.encode(), "<귀사 프로젝트>".encode())
            z.writestr(f"{NAME}/{rel}", data)
        z.writestr(f"{NAME}/.env.example", env)
        z.writestr(f"{NAME}/env.example", env)  # 맥에서는 점으로 시작하는 파일이 안 보인다
        z.write(ROOT / "exe_build" / "소스코드_실행방법.txt", f"{NAME}/실행방법.txt")
    with zipfile.ZipFile(out) as z:
        names = [n.split("/", 1)[1] for n in z.namelist()]
        bad = [n for n in names if Path(n).name in {".env", "token.json", "credentials.json"}]
        bad += [n for n in names if n.startswith(("samples/", "data/")) or n.endswith(".xlsx")]
        bad += [n for n in names if OUR_DB.encode() in z.read(f"{NAME}/{n}")]
    if bad:
        raise SystemExit(f"들어가면 안 되는 파일: {bad}")
    print(out, len(names))


if __name__ == "__main__":
    main(sys.argv[1])
