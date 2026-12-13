"""Vercel 백엔드 시작점(vercel.json services.backend.entrypoint = "main:app", 12/13). 담당: KHS

실제 앱은 app/main.py다. 로컬 실행은 그대로: cd backend && uvicorn app.main:app --reload --port 8000

앱을 불러오다 실패하면(Vercel에서 FUNCTION_INVOCATION_FAILED만 보이고 원인을 모르던 문제, HS 12/13)
대신 작은 앱을 띄워 /api/... 요청에 오류 종류·메시지·마지막 위치만 JSON으로 돌려준다.
값(키·환경 변수)은 넣지 않고, 메시지 안의 긴 토큰처럼 보이는 글자는 가린다.
"""

import re
import traceback

try:
    from app.main import app
except Exception as exc:  # noqa: BLE001 — 시작 실패 원인을 화면에서 보이게
    _tb = traceback.extract_tb(exc.__traceback__)[-4:]
    _where = [
        "/".join(f.filename.replace("\\", "/").split("/")[-3:]) + f":{f.lineno} {f.name}"
        for f in _tb
    ]
    _msg = re.sub(r"[A-Za-z0-9_\-]{24,}", "[가림]", str(exc))[:800]
    _info = {
        "error": {
            "code": "startup_failed",
            "type": type(exc).__name__,
            "message": _msg,
            "where": _where,
        }
    }

    async def app(scope, receive, send):  # type: ignore[no-redef]
        if scope["type"] != "http":
            return
        import json

        body = json.dumps(_info, ensure_ascii=False).encode("utf-8")
        await send(
            {
                "type": "http.response.start",
                "status": 500,
                "headers": [(b"content-type", b"application/json; charset=utf-8")],
            }
        )
        await send({"type": "http.response.body", "body": body})


__all__ = ["app"]
