# 버그: 신규 화주 등록 성공 후 공통 화주 목록에 나오지 않음 (재현됨)

- 기록: 2026-12-01 · JUJ · 브랜치 `JUJ-settings-store`
- 상태: **재현됨, 미수정** (원인 코드는 KHS 담당 공통 코드) — 수정 방향 A안 확정, KHS 승인 대기: [pending-core-shippers-khs.md](pending-core-shippers-khs.md)
- 화면에서 겪은 "신규 화주 등록 오류"와 같은 원인인지는 **확정하지 않음**

## 재현 (별도 임시 DATA_DIR, 외부 접속 차단, 가상 부호·별칭)
1. `POST /api/settings/shippers` (통관고유부호 TEST…, 별칭 Q) → **200**, 새 id `S0003`
2. `GET /api/core/shippers` → `['A', 'B']` — **신규 화주 없음**
3. `GET /api/settings/shippers` → `['A', 'B', 'S0003']` — 신규 화주 있음
4. `DELETE /api/settings/shippers/S0003` (API 직접) → 200, 목록에서 빠짐

## 원인
- 커밋 `cdea86c`(설정 저장 DATA_DIR 분리)부터 신규 화주는 저장소 `backend/rules/shippers/`가 아니라 `DATA_DIR/shipper_settings.json`에만 등록된다.
- `/core/shippers`(`backend/app/core/router.py`, KHS)는 저장소 `rules/shippers/*.json`만 훑는다.
- 이 목록을 쓰는 `useShipper()`(`frontend/lib/hooks/useShipper.ts`, KHS) → 화주 선택·관리(`/settings`)·모든 탭의 화주 고르기에 신규 화주가 안 보인다.

## 화면 증상(코드 기준)
- 등록 직후 안내에 이름 대신 내부 id가 나오고 카드가 안 생김(`app/settings/page.tsx` onAdded)
- 카드가 없어 화면에서 삭제 불가
- 다른 탭 화주 고르기에도 안 보임
- 규칙 설정(`/settings/rules`, `/settings/shippers` 사용)에는 보임

## 수정 후보
- A: `core/router.py` `shippers()` → A4 공개 함수 `list_shippers()` 반환 (KHS 승인 필요, 근본 해결)
- B: `app/settings/page.tsx`가 목록을 `/settings/shippers`에서 받기 (화주 선택·관리만 해결, 임시)
