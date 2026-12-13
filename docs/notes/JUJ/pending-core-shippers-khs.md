# 보류: `/core/shippers`를 A4 `list_shippers()`로 (KHS 승인 후 반영)

- 기록: 2026-12-01 · JUJ · 관련 버그: [bug-new-shipper-list.md](bug-new-shipper-list.md)
- 결정: **A안을 최종 수정 방향으로 확정** (JUJ). `backend/app/core/router.py`는 KHS 담당 공통 코드라 **KHS 승인 전까지 수정하지 않음**
- 상태: 보류(KHS 검토 대기)

## 왜 필요한가
- 커밋 `cdea86c`부터 화면에서 추가한 화주는 `DATA_DIR/shipper_settings.json`에만 있고, 삭제는 저장소 파일을 지우지 않고 삭제 표시만 한다.
- 지금 `/core/shippers`는 저장소 `rules/shippers/*.json`만 훑어서
  1. 신규 화주가 공통 화주 고르기(`useShipper`)·화주 선택·관리(`/settings`)·모든 탭에 안 보이고
  2. 예전 방식으로 저장소에 만든 화주 파일은 삭제 표시를 해도 계속 보인다.
- A4 `list_shippers()`는 저장소 화주 + DATA_DIR 신규 화주를 합치고 삭제된 화주를 뺀다(응답 형식 같음).

## 최소 변경 diff (KHS 검토용, 아직 적용 안 함)
```diff
--- a/backend/app/core/router.py
+++ b/backend/app/core/router.py
@@
-import json
-
 from fastapi import APIRouter, Depends
 from pydantic import BaseModel

 from app.core import connections, llm
 from app.core.auth.deps import require_login
-from app.core.config import REPO_ROOT, get_settings
+from app.core.config import get_settings
 from app.core.errors import AppError
 from app.core.google_router import router as google_router
 from app.core.storage import drive, gmail

 router = APIRouter(prefix="/core", tags=["core"])
 router.include_router(google_router)  # /core/google/...
-RULES_DIR = REPO_ROOT / "backend" / "rules" / "shippers"
@@
 @router.get("/shippers", dependencies=[Depends(require_login)])
 def shippers() -> list[dict]:
-    """화주 목록(가명). rules/shippers/*.json의 shipper_id·display_name만 돌려준다."""
-    out = []
-    for p in sorted(RULES_DIR.glob("*.json")):
-        data = json.loads(p.read_text(encoding="utf-8"))
-        out.append(
-            {
-                "shipper_id": data.get("shipper_id", p.stem),
-                "display_name": data.get("display_name", p.stem),
-            }
-        )
-    return out
+    """화주 목록(가명). 저장소 기본 화주 + 화면에서 추가한 화주(DATA_DIR), 삭제된 화주 제외.
+    A4 공개 함수만 부른다(AGENTS 4-2). 함수 안에서 불러 core → 영역 import 순서 문제를 피한다."""
+    from app.a4_settings.shippers.service import list_shippers
+
+    return list_shippers()
```
- `json`·`REPO_ROOT`·`RULES_DIR`은 이 함수에서만 쓰여 함께 지운다(다른 파일에서 `core.router.RULES_DIR`를 불러오는 곳 없음, ruff F401 방지).
- 응답 형식 `[{shipper_id, display_name}]`와 로그인 필요(`require_login`)는 그대로.

## 검증 항목 (반영 후)
1. `pytest app/core` — 특히 `core/auth/tests/test_auth.py`: `/api/core/shippers` 로그인 없으면 401, 로그인하면 200
2. `pytest app/a4_settings` 전부 통과
3. 새 테스트(JUJ 추가 예정, `a4_settings` 안): 임시 DATA_DIR에서 신규 화주 등록 → `GET /api/core/shippers`에 나옴 → 삭제 → 빠짐 / 기본 A·B는 항상 나옴 / 응답에 통관고유부호 없음
4. 백엔드 전체 pytest(격리 실행) — 기존 실패 1건(`test_missing_field_filled_by_ai_only`, 이 변경과 무관) 외 새 실패 없음
5. `ruff check` / `ruff format --check` (backend/app/core/router.py 포함)
6. 화면: 화주 선택·관리(`/settings`)에서 신규 화주 등록 → 카드·이름 표시 → 작업 화주로 고르기 → 다른 탭(서류 등록·검역 리스트) 화주 고르기에 보임 → 카드에서 삭제 → 모든 목록에서 빠짐
7. 실행 전후 저장소 `backend/rules/` 해시·`git status` 변화 없음

## 함께 검토 요청: 화주 삭제 창에 이전 오류 문구가 남음 (KHS 화면)
- 파일: `frontend/components/settings/ShipperPicker.tsx` (담당: KHS 화면 · JUJ 화주 API)
- 증상: 삭제가 실패해 확인 창에 오류 문구가 뜬 뒤 창을 닫고, 다른 화주(또는 같은 화주)의 삭제 창을 다시 열면 **이전 오류 문구가 그대로 보일 수 있다.**
- 원인: 오류 상태(`error`)를 삭제를 시도할 때(`remove()` 시작)만 비우고, 삭제 창을 열거나 닫을 때는 비우지 않는다.
- 최소 변경 제안(아직 적용 안 함):
```diff
-                  onClick={() => setRemoving(s)}
+                  onClick={() => {
+                    setError(null); // 새로 여는 삭제 창에 이전 오류를 남기지 않는다
+                    setRemoving(s);
+                  }}
```
- 검증: 삭제 실패(예: 서버 500) → 창 닫기 → 다른 화주 삭제 창 열기 → 오류 문구가 없어야 함. `npm run typecheck`·`lint`·`build`.
- 영향: 표시만의 문제이며 데이터·삭제 동작에는 영향 없음. 위 `/core/shippers` 반영 후 화면 삭제 테스트 때 함께 확인.

## 참고
- 반영 전까지는 화면에서 신규 화주를 다른 탭에서 쓸 수 없고, 화면에서 삭제할 수 없다. 등록·삭제 API 자체는 정상(재현 확인).
