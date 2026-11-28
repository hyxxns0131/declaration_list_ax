"""구글 로그인 → token.json 만들기 (드라이브·Gmail 연동용). 담당: KHS (HS 요청 11/28)

준비: 구글 클라우드 콘솔에서 받은 OAuth 클라이언트(데스크톱 앱) 파일을 저장소 맨 위에 credentials.json으로 둔다
(.env의 GOOGLE_CREDENTIALS_FILE로 다른 위치 지정 가능). 이 파일과 token.json은 커밋하지 않는다(.gitignore).

실행: cd backend && .venv/bin/python scripts/google_login.py
→ 브라우저가 열리면 회사 구글 계정으로 로그인·허용 → token.json(.env GOOGLE_TOKEN_FILE 위치)이 생긴다.
새 라이브러리 없이 표준 라이브러리 + httpx만 쓴다. 토큰 값은 화면에 찍지 않는다.
"""

import http.server
import json
import secrets
import sys
import threading
import urllib.parse
import webbrowser
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.config import get_settings  # noqa: E402

SCOPES = [
    "https://www.googleapis.com/auth/drive",  # 접수 폴더 읽기·사본 저장·처리완료 이동
    "https://www.googleapis.com/auth/gmail.send",  # 만료 알림 메일
]
AUTH_URI = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URI = "https://oauth2.googleapis.com/token"


def main() -> None:
    s = get_settings()
    cred_path = s.path(s.google_credentials_file)
    token_path = s.path(s.google_token_file)
    if not cred_path.exists():
        sys.exit(
            f"{cred_path.name}이 없습니다. 구글 클라우드 콘솔 OAuth 클라이언트(데스크톱 앱) 파일을 저장소 맨 위에 두세요."
        )
    raw = json.loads(cred_path.read_text(encoding="utf-8"))
    client = raw.get("installed") or raw.get("web") or {}
    if not client.get("client_id"):
        sys.exit("credentials.json 형식이 다릅니다(installed/web 클라이언트가 아님).")

    got: dict[str, str] = {}
    state = secrets.token_urlsafe(16)

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self) -> None:  # noqa: N802
            q = dict(urllib.parse.parse_qsl(urllib.parse.urlparse(self.path).query))
            if q.get("state") == state and "code" in q:
                got["code"] = q["code"]
                msg = "로그인 완료. 이 창을 닫고 프로그램으로 돌아가세요."
            else:
                msg = "로그인하지 못했습니다. 터미널을 확인하세요."
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(f"<p>{msg}</p>".encode())

        def log_message(self, *args: object) -> None:  # 요청 줄(코드 포함)을 찍지 않는다
            pass

    server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
    redirect = f"http://127.0.0.1:{server.server_port}/"
    url = (
        AUTH_URI
        + "?"
        + urllib.parse.urlencode(
            {
                "client_id": client["client_id"],
                "redirect_uri": redirect,
                "response_type": "code",
                "scope": " ".join(SCOPES),
                "access_type": "offline",
                "prompt": "consent",
                "state": state,
            }
        )
    )
    print("브라우저에서 구글 로그인 창을 엽니다. 안 열리면 아래 주소를 브라우저에 붙여 넣으세요.\n")
    print(url + "\n")
    webbrowser.open(url)
    thread = threading.Thread(target=server.handle_request)
    thread.start()
    thread.join(timeout=300)
    server.server_close()
    if "code" not in got:
        sys.exit("5분 안에 로그인하지 않았거나 거부했습니다. 다시 실행해 주세요.")

    r = httpx.post(
        client.get("token_uri") or TOKEN_URI,
        data={
            "code": got["code"],
            "client_id": client["client_id"],
            "client_secret": client.get("client_secret", ""),
            "redirect_uri": redirect,
            "grant_type": "authorization_code",
        },
        timeout=30,
    )
    if r.status_code >= 300:
        sys.exit(
            f"토큰 받기 실패({r.status_code}). credentials.json이 데스크톱 앱 클라이언트인지 확인하세요."
        )
    tok = r.json()
    if not tok.get("refresh_token"):
        sys.exit(
            "refresh_token을 받지 못했습니다. 구글 계정 설정 › 보안 › 타사 앱 접근에서 이 앱을 지우고 다시 실행하세요."
        )
    data = {
        "token": tok["access_token"],
        "refresh_token": tok["refresh_token"],
        "token_uri": client.get("token_uri") or TOKEN_URI,
        "client_id": client["client_id"],
        "client_secret": client.get("client_secret", ""),
        "scopes": SCOPES,
        "expiry": (
            datetime.now(UTC) + timedelta(seconds=int(tok.get("expires_in", 3600)))
        ).isoformat(),
    }
    token_path.write_text(json.dumps(data), encoding="utf-8")
    print(f"완료: {token_path.name}을 만들었습니다. 백엔드를 다시 켜면 드라이브 연동이 켜집니다.")


if __name__ == "__main__":
    main()
