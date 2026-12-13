"""FastAPI 시작점. 영역 라우터 6개(core + a0~a4)만 등록한다. 1일차 고정, PM만 수정 (AGENTS 4-3). 담당: KHS

실행: cd backend && uvicorn app.main:app --reload --port 8000
"""

import json
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware

from app.a0_reader.router import router as reader_router
from app.a1_history.router import router as history_router
from app.a2_registry.router import router as registry_router
from app.a3_judge.router import router as judge_router
from app.a4_settings.router import router as settings_router
from app.core import masking
from app.core.auth.deps import require_login
from app.core.auth.router import router as auth_router
from app.core.config import get_settings
from app.core.errors import install_handlers
from app.core.router import router as core_router
from app.core.storage import local_db, work_snapshot


@asynccontextmanager
async def lifespan(_: FastAPI):
    local_db.migrate()
    # 이 PC: 서류를 읽은 결과를 드라이브에 올려 배포 서버도 같은 데이터를 보이게(2분마다, 바뀐 것 있을 때만, HS 12/13)
    work_snapshot.start_background()
    yield
    work_snapshot.stop_background()


app = FastAPI(title="declaration_list", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=get_settings().cors_origin_list,
    allow_methods=["*"],
    allow_headers=["*"],
)
install_handlers(app)

# 화면으로 나가는 모든 API 응답(검역 리스트·판단·등록·설정·연결 등)에서 화주명·연락처·사업자번호를 [화주]로
# 가리고, 화주 표기는 A사·B사로 바꾼다(팀 규칙, HS 결정 11/30). 원래 값은 서버 안에 그대로 두고 응답만 바꾼다.
# 가리기 함수는 core/masking 한 곳. JSON 응답만(엑셀·PDF 내려받기 파일은 그대로).
SCREEN_MASK_PREFIXES = ("/api/",)
SCREEN_MASK_SKIP = ("/api/core/auth",)  # 로그인 토큰은 건드리지 않는다


@app.middleware("http")
async def mask_screen_responses(request: Request, call_next):
    response = await call_next(request)
    path = request.url.path
    if not path.startswith(SCREEN_MASK_PREFIXES) or path.startswith(SCREEN_MASK_SKIP):
        return response
    if not response.headers.get("content-type", "").startswith("application/json"):
        return response
    body = b"".join([chunk async for chunk in response.body_iterator])
    try:
        data = json.loads(body)
    except ValueError:
        data = None
    if data is not None:
        body = json.dumps(masking.mask_screen(data), ensure_ascii=False).encode("utf-8")
    headers = {k: v for k, v in response.headers.items() if k.lower() != "content-length"}
    return Response(body, status_code=response.status_code, headers=headers)


API = "/api"
# 로그인 없이: /core/health, /core/auth/*
app.include_router(core_router, prefix=API)
app.include_router(auth_router, prefix=API)
# 나머지는 전부 로그인 필요
LOGIN = [Depends(require_login)]
for r in (reader_router, history_router, registry_router, judge_router, settings_router):
    app.include_router(r, prefix=API, dependencies=LOGIN)
