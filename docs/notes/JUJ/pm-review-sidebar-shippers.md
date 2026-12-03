# PM 리뷰 요청: 왼쪽 사이드바 화주 세로 목록 (공통 화면 변경)

- 기록: 2026-12-03 · JUJ · 브랜치 `JUJ-sidebar-shippers`(origin/dev `6d655a6`에서 시작)
- 범위: 공통 왼쪽 사이드바의 '작업 화주' 상자와 [화주관리] 버튼을 화주 세로 목록으로 대체. 상단 탭·오른쪽 작업 화면·다른 메뉴는 그대로.

## 공통(KHS) 파일 변경 — 리뷰 필요
| 파일 | 변경 | 이유 |
|---|---|---|
| `frontend/components/auth/AuthGate.tsx` | import 2줄 교체(`ShipperBadge`·`ShipperManagerButton` → `ShipperSidebarList`), 사이드바의 `<ShipperBadge />`·`<ShipperManagerButton />` 두 줄을 `<ShipperSidebarList open={open} />` 한 줄로 | 사이드바 공통 틀에 목록을 넣을 자리가 이 파일뿐. 목록·팝업은 JUJ 부품으로 분리 |
| `frontend/lib/hooks/useShipper.ts` | `notifyShippersChanged()` 함수 추가(기존 'dl-shipper-changed' 창 이벤트만 보냄, 6줄) | 화주 추가·삭제 뒤 작업 화주를 바꾸지 않고 공통 목록만 바로 다시 읽게. 기존 `rememberShipper`는 작업 화주를 바꾸고, `forgetShipper`는 선택을 지워서 쓸 수 없음 |

- `components/home/CurrentShipper.tsx`의 `ShipperBadge`는 고치지 않았고, 이제 쓰는 곳이 없다(지울지는 KHS 판단). `ShipperGate`는 그대로 쓴다.

## JUJ 파일
- `frontend/components/settings/ShipperSidebarList.tsx` (새 파일): 화주 세로 목록 + 이름 옆 [⚙ 화주설정] + 목록 아래 [＋ 화주 추가]
- `frontend/components/settings/ShipperManager.tsx`: `shipperId`·`onDeleted` 선택 props(한 화주 모드: 왼쪽 목록 없이 그 화주만, 공통 작업 화주는 바꾸지 않음). 삭제 뒤 `notifyShippersChanged`. `/settings/rules/` 페이지 동작은 그대로
- `frontend/lib/text/settings.ts`: `sidebar` 문구
- `frontend/components/settings/ShipperManagerButton.tsx`: 쓰는 곳이 없어짐(파일은 남겨 둠 — 지울지 확인)

## 동작
- 화주명 클릭 → 공통 작업 화주 변경(`useShipper.setShipperId` → 모든 탭이 같은 값). 지금 작업 화주는 하늘색 줄 + '작업 중'
- [⚙ 화주설정] → 그 화주의 설정 팝업(실적 구분 기준 포함 기존 설정 전체, 시험 실행·저장·삭제, 드라이브 자동 표시). **작업 화주는 바꾸지 않음**. 이름 버튼과 ⚙ 버튼은 서로 감싸지 않는 별개 버튼 + ⚙ 클릭은 전파를 막음
- 팝업 닫기(×·Esc·바깥 클릭): 저장하지 않은 변경이 있으면 확인. 안쪽 창(시험 실행·삭제 확인)의 Esc는 그 창만 닫음
- 팝업에서 그 화주를 삭제하면 팝업이 닫히고 목록에서 바로 빠짐(작업 중이던 화주면 선택도 지움)
- [＋ 화주 추가] → 기존 등록 창. 등록되면 목록에 바로 나타남(작업 화주는 그대로, 고르려면 이름 클릭)
- 팝업 겹침 수정(12/03): 설정·추가 팝업을 `createPortal`로 `document.body`에 그림(사이드바의 `position: sticky` 쌓임 맥락에 갇혀 오른쪽 카드가 팝업 위로 올라오던 문제). 공통 `Modal`은 고치지 않음. 브라우저에서만 그림(서버 렌더링 중 document 접근 없음)
- 사이드바를 접으면(☰) 화주 첫 글자 버튼과 ＋만 보이고 ⚙는 숨김(펼친 상태에서 사용)
