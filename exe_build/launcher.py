"""exe 시작점. 기존 서버(app.main)를 그대로 띄우고, 빌드된 화면을 같은 주소에서 보여 준다.

기존 코드는 고치지 않는다. .env·data·token.json은 모두 exe 옆 폴더에 둔다.
옵션: --google-login (구글 드라이브용 로그인을 한 번 하고 끝낸다)
"""

import json
import mimetypes
import os
import secrets
import shutil
import socket
import subprocess
import sys
import threading
import time
import traceback
import urllib.request
import webbrowser
from pathlib import Path

APP_NAME = "검역리스트"
DEFAULT_PORT = 8001
HEALTH = "/api/core/health"
HOME = Path(sys.executable).resolve().parent  # exe가 있는 폴더
BUNDLE = Path(getattr(sys, "_MEIPASS", HOME))  # _internal
QUIET = bool(os.environ.get("EXE_NO_BROWSER"))  # 자동 점검용: 브라우저·입력 대기 없음


def say(text: str) -> None:
    print(text, flush=True)


def stop(text: str, code: int = 1) -> None:
    say(text)
    if not QUIET:
        try:
            input("\n[Enter] 키를 누르면 창이 닫힙니다. ")
        except EOFError:
            pass
    raise SystemExit(code)


def prepare_console() -> None:
    for stream in (sys.stdout, sys.stderr):
        if stream is not None:
            stream.reconfigure(encoding="utf-8", errors="replace")
    if sys.platform != "win32":
        return
    import ctypes

    k = ctypes.windll.kernel32
    k.SetConsoleOutputCP(65001)
    k.SetConsoleTitleW(APP_NAME)
    # 검은 창을 마우스로 누르면 프로그램이 멈추는 '빠른 편집'을 끈다
    k.GetStdHandle.restype = ctypes.c_void_p
    k.SetConsoleMode(ctypes.c_void_p(k.GetStdHandle(-10)), 0x0080 | 0x0001 | 0x0002 | 0x0004)


def ensure_env() -> None:
    """.env가 없으면 .env.example로 만들고 메모장으로 연다. 로그인 서명 키는 PC마다 새로 만든다."""
    env = HOME / ".env"
    if env.exists():
        return
    if (HOME / ".env.txt").exists():
        stop("설정 파일 이름이 '.env.txt'로 되어 있습니다. 이름을 '.env'로 바꾼 뒤 다시 실행하세요.")
    lines = (HOME / ".env.example").read_text(encoding="utf-8").splitlines()
    lines = [
        f"AUTH_SECRET_KEY={secrets.token_urlsafe(48)}" if x.strip() == "AUTH_SECRET_KEY=" else x
        for x in lines
    ]
    env.write_text("\n".join(lines) + "\n", encoding="utf-8")
    if sys.platform == "win32" and not QUIET:
        subprocess.Popen(["notepad.exe", str(env)])
    stop(
        "처음 실행이라 설정 파일(.env)을 만들었습니다.\n"
        "메모장에서 아래 값을 = 뒤에 넣고 저장한 다음, 프로그램을 다시 실행하세요.\n"
        "  - ADMIN_USERNAME : 로그인 아이디\n"
        "  - ADMIN_PASSWORD : 로그인 비밀번호 (12자 이상)\n"
        "  - OPENAI_API_KEY : OpenAI API 키",
        0,
    )


def port_free(port: int) -> bool:
    with socket.socket() as s:
        return s.connect_ex(("127.0.0.1", port)) != 0


def is_ours(port: int) -> bool:
    """이미 켜져 있는 같은 프로그램인지."""
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/__exe__", timeout=2) as r:
            return json.load(r).get("app") == APP_NAME
    except (OSError, ValueError):
        return False


def pick_port() -> int:
    for port in range(DEFAULT_PORT, DEFAULT_PORT + 100, 10):
        if port_free(port):
            return port
        if is_ours(port):
            say("이미 실행 중입니다. 화면만 다시 엽니다.")
            if not QUIET:
                webbrowser.open(f"http://127.0.0.1:{port}/")
            raise SystemExit(0)
    stop("쓸 수 있는 포트가 없습니다. PC를 다시 시작한 뒤 실행하세요.")
    raise AssertionError


def open_when_ready(url: str) -> None:
    for _ in range(120):
        try:
            with urllib.request.urlopen(url + HEALTH, timeout=2):
                break
        except OSError:
            time.sleep(0.5)
    else:
        return
    say(f"\n준비됐습니다: {url}\n이 창을 닫으면 프로그램이 꺼집니다. 쓰는 동안에는 열어 두세요.\n")
    if not QUIET:
        webbrowser.open(url + "/")


def google_login() -> None:
    from app.core.storage import google_auth

    if google_auth.client_config() is None:
        stop(".env에 GOOGLE_CLIENT_ID와 GOOGLE_CLIENT_SECRET을 먼저 넣어 주세요.")
    say("브라우저에서 구글 계정으로 로그인하고 권한을 허용하세요...")
    google_auth.login()
    stop("구글 로그인을 마쳤습니다. 이제 프로그램을 실행하세요.", 0)


def serve() -> None:
    port = pick_port()
    url = f"http://127.0.0.1:{port}"
    # .env보다 먼저 적용되는 값: 화면과 서버가 같은 주소를 쓴다
    os.environ["CORS_ORIGINS"] = url
    os.environ["API_PORT"] = str(port)
    os.environ["B1_API_BASE"] = f"{url}/api/b1"
    say(f"{APP_NAME}을(를) 켜는 중입니다. 잠시 기다려 주세요...")

    import uvicorn
    from fastapi.staticfiles import StaticFiles

    from app.core.config import get_settings
    from app.main import app

    # 공개 자료(재질 코드·약어, 공전 원문): Supabase가 없으면 프로그램이 이 파일을 읽는다
    for name in ("public_seed.sql", "public_law.json"):
        shutil.copyfile(BUNDLE / "seed" / name, get_settings().data_path / name)

    # Windows 레지스트리에 따라 js가 text/plain으로 나가 화면이 안 뜨는 일을 막는다
    mimetypes.add_type("text/javascript", ".js")
    mimetypes.add_type("text/css", ".css")
    app.add_api_route("/__exe__", lambda: {"app": APP_NAME}, include_in_schema=False)
    app.mount("/", StaticFiles(directory=BUNDLE / "web", html=True), name="web")

    threading.Thread(target=open_when_ready, args=(url,), daemon=True).start()
    uvicorn.run(app, host="127.0.0.1", port=port, log_level="warning")


def main() -> None:
    prepare_console()
    os.chdir(HOME)
    ensure_env()
    if "--google-login" in sys.argv:
        google_login()
    serve()


if __name__ == "__main__":
    try:
        main()
    except Exception:  # 창이 바로 닫혀 이유를 못 보는 일을 막는다
        traceback.print_exc()
        stop("\n오류가 나서 실행하지 못했습니다. 이 화면을 캡처해 담당자에게 보내 주세요.")
