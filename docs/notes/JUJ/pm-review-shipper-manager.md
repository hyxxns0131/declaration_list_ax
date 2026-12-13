# PM 리뷰 요청: 사이드바 [화주관리] 팝업 (공통 화면 변경)

- 기록: 2026-12-02 · JUJ · 브랜치 `JUJ-drive-auto`(드라이브 자동 표시 작업과 같은 작업 폴더)
- 범위: 왼쪽 사이드바 [화주관리] 클릭 → 화주 선택·추가·삭제 + 화주별 규칙 설정 팝업. 상단 '기업 설정' 탭과 /settings 주소는 그대로.

## 공통(KHS) 파일 변경 — 리뷰 필요
| 파일 | 변경 | 이유 |
|---|---|---|
| `frontend/components/auth/AuthGate.tsx` | import 1줄 + 사이드바 `ShipperBadge` 아래 `<ShipperManagerButton open={open} />` 1줄(주석 포함 3줄) | 사이드바는 공통 틀이라 버튼을 넣을 자리가 이 파일뿐. 버튼·팝업 본문은 JUJ 부품으로 분리해 공통 파일 변경을 최소화 |

## JUJ 파일
- `frontend/components/settings/ShipperManager.tsx` (새 파일): 예전 `app/settings/rules/page.tsx` 본문을 옮긴 공용 부품 + 현재 화주 [삭제](기본 A·B 불가, 확인 창, 창 열 때 이전 오류 초기화)
- `frontend/components/settings/ShipperManagerButton.tsx` (새 파일): 사이드바 버튼 + 팝업(공통 `Modal`), 저장하지 않은 변경이 있으면 닫기 전에 확인
- `frontend/app/settings/rules/page.tsx`: `ShipperManager`를 쓰는 얇은 페이지로(주소·동작 동일)
- `frontend/lib/text/settings.ts`: `manager.button`·`manager.title` 문구

## 동작
- 팝업 본문 = 규칙 설정 페이지와 같은 부품 → 현품사진 설정·재질 판단 순서·드라이브 자동 표시·시험 실행·저장이 그대로
- 화주를 고르면 `rememberShipper`로 모든 탭의 작업 화주도 같이 바뀜(기존 규칙 설정 페이지와 같음)
- 닫기(×·Esc·바깥 클릭): 저장하지 않은 변경이 있으면 확인 창

## 드라이브 접수 폴더 이름 표시 (12/03 갱신)
- 화주명 가림 목록(`DATA_DIR/mask_names.json`, 공통 `core/mask_names` 방식으로 생성, PC 안에만)이 있으면 폴더명(B/L 번호·영문·숫자 포함)과 파일 이름을 보여 주고, 공통 `core/masking` 화면 마스킹으로 실제 화주명 부분만 `[화주]`로 가린다. 목록이 없으면 이름을 보내지 않고 종류만(원문 표시 우회 없음).
- 공통 코드(`core/masking`·`core/mask_names`)는 고치지 않고 호출만 한다. 폴더·파일 ID는 응답에 넣지 않는다.

## 병합 확인 (12/03)
- origin/dev `724e59d`와 저장소 밖 임시 복사본에서 `git merge-tree` → 충돌 없음. `AuthGate.tsx`는 dev가 바꾸지 않아 병합 결과가 이 브랜치와 같다.
- dev의 탭 5(품목사항) 삭제(`nav.ts`)와 겹치는 참조 없음. 병합 결과로 typecheck·lint·ruff 통과.
- 확인 필요: 바뀐 탭 줄에서 사이드바 [화주관리] 버튼 위치·모양(병합 화면은 직접 보지 않음).
