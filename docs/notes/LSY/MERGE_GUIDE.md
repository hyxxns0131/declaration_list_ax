# MERGE_GUIDE — LSY 브랜치 머지·탭 합치기 안내 (12/05, LSY)

> **PM(KHS)·PM의 AI 코딩 도구에게:** `LSY` 브랜치를 머지하거나 탭 2·3·4를 합칠 때 이 파일을 **먼저 끝까지 읽는다.**
> 이 파일은 요약·순서표다. 자세한 내용은 아래 두 문서에 있다.
> - 부품 props·끼울 자리: [부품_설명_탭합치기.md](부품_설명_탭합치기.md)
> - 커밋별 변경·요청 전체 목록: [PR_1204.md](PR_1204.md)
>
> 화주 실명·키·실제 서류 값은 없다. 결정이 필요한 것은 고치지 말고 PM이 정한다(AGENTS 0-8 5).

---

## 0. AI 도구가 머지할 때 지킬 순서

1. **담당 경계:** 아래 1장의 "LSY 담당 밖 파일"만 PM 확인 대상이다. LSY 담당 파일(`a3_judge/` `a2_registry/` `components/judge/` `components/registry/` `app/judge/` `app/registry/` `lib/api|text/judge·registry.ts`)은 그대로 받는다.
2. **충돌이 나면:** LSY 부품 파일은 LSY 쪽을 기준으로 둔다. 탭 페이지·`lib/nav.ts`·`layout.tsx`는 PM 쪽을 기준으로 두고, 2장 표대로 부품만 다시 끼운다.
3. **검역이력 표는 하나만 쓴다:** 메인은 `components/judge/FinalEditTable`이다(12/03 회의). KHS의 `components/review/ListTable`에서 살릴 기능이 있으면 지우지 말고 LSY에게 알린다.
4. **머지 뒤 확인:** 6장 명령을 모두 돌린다.
5. **지우지 않는다:** 쓰이지 않는 함수(예: `a2_registry/router.py`의 `store_folder`)도 사람 확인 없이 지우지 않는다.

## 1. LSY 담당 밖인데 바뀐 파일 (PM 확인)

| 파일 | 바뀐 것 | 근거 |
|---|---|---|
| `frontend/lib/nav.ts` | 사이드바 `icon` 타입 `string` → `ReactNode`, 품목사항 메뉴 아이콘을 `DownloadIcon`으로 | 사이드바 3개는 PM 허락 12/03. 아이콘 타입 변경은 **확인 필요** |
| `frontend/lib/types/registry.ts` | `AlertsOut.expired?` 추가(이미 만료된 건, 화면만·메일 없음) | 기능 2(12/04부터 LSY도 수정). 타입 폴더 주인은 KHS → **확인 필요** |

그 밖의 공통 파일(`core/` `main.py` `layout.tsx` `components/ui/` `a0_reader` `a1_history`)은 **고치지 않았다.**

## 2. 합친 탭에 끼우는 자리

```
홈 = 만료 알림(기능 2, 숫자·급한 것만)
큰 탭: 검역신고 리스트
  ① 판단 수정  ← 기능 1 선적서류 올리기 + 기능 2 수입신고서·성적서 올리기 + 기능 3 판단·수정
  ② 검역이력   ← 엑셀처럼 보기·수정(검토용)
  ③ 품목사항   ← 최종 결과물
따로 탭: 실적 관리 ← 실적 현황 · 모델별 수입신고서 · 해외제조업소 코드
```
(LSY 이해 기준이다. PM 확정 전이라 **확인 필요**)

| 자리 | 끼울 부품 | 메모 |
|---|---|---|
| 홈 | `registry/ExpiryAlerts` `{shipperId, reloadKey}` | 자세한 목록은 실적 관리 탭에 두어 겹치지 않게 |
| ① 판단 수정 | `judge/FinalEditTable` `{shipperId, rows, decls, columns}`, `judge/JudgeEvidence`, `registry/RecordUpload` `{shipperId, shipperName, onClose, onDone}` + 드라이브 가져오기 버튼 | 가져오기는 `lib/api/registry.ts`의 `driveImportRegistry`를 부르면 됨(지금은 `app/registry/page.tsx` 안에 있음) |
| ② 검역이력 | `judge/ItemSheetView({embedded: true})` (안에 `FinalEditTable`) | ①과 같은 저장 경로(`PATCH /history/{id}` final_value) |
| ③ 품목사항 | `judge/ItemSheetPanel`, `judge/ItemSheetButton` | ①·②에서 체크 → `/judge/items/?rows=a,b` |
| 실적 관리 | `RecordFilter`+`RecordTable`, `DeclOverview`, `FactoryCodeTable` | 값을 고치면 백엔드가 자동으로 다시 판단 |

- 화주는 부품이 `useShipper` 공용 값을 스스로 읽는다(따로 넘기지 않음).
- 구글 시트 반영은 `judge/historySync.scheduleHistorySync` 하나만 쓴다.

## 3. 백엔드 연결점 (다른 영역이 부르는 공개 함수)

| 함수 | 부르는 쪽 | 하는 일 |
|---|---|---|
| `a1_history.fill.service.fill(shipper_id)` | a2_registry(등록·가져오기·실적 수정·모델-실적 확정/취소 뒤) | 지금 규칙 기간 행 다시 판단(final_value 유지) |
| `a3_judge.snapshot.snapshot(shipper_id)` | KHS `core/storage/rule_versions` | 기업 설정 버전 기록용 결과물(확인함·승인 행만) |
| `a2_registry.drive_sync.service.save_upload` | a2_registry router(commit) | A2-4: 올린 서류 → 연습용 드라이브 `서류 접수/{화주}기업/현품 사진 및 라벨/{모델·실적번호}/` |

새로 생기는 로컬 파일(`DATA_DIR`, git 제외): `registry_item_codes.json` `registry_decl_factories.json` `registry_photo_specs.json` `registry_drive_sync.json`

## 4. ⚠ PM 알림·결정 요청 (꼭 읽기)

**제조사 판단 (12/04 LSY 업무 판단)**
1. **RULES 11-7 예외:** 같은 제품이면 제조사는 **탭 2 수입신고서 제조사 > 선적서류 업소 등록번호 > C/O 회사명 조회** 순서로 쓴다. B/L·CI의 회사는 수출자일 수 있기 때문이다. RULES에 예외 한 줄 반영을 부탁한다.
2. **선적서류에만 있는 제조사도 무시하지 않는다.** 선적서류에서 해외제조업소 등록번호(업소 코드)를 찾으면 해외제조업소로 보고 탭 2 공장 목록에도 넣는다(출처 "선적서류 수입신고서", 확인 필요).
3. **탭 2가 선적서류 폴더의 '수입신고서' 파일도 읽는다.** 드라이브는 읽기만 한다. 스캔본은 PC 안 OCR(`a0_reader` 공개 함수)로 읽고 밖으로 보내지 않는다.

**KHS 영역 요청**
4. B사 B/L 번호 판독 오류 → 유니패스 조회 실패(입항일·화물관리번호·반입일 빈 칸).
5. 담당자가 B/L을 고치면 유니패스 조회용 `shipment_bl`도 바꾸기.
6. `core/unipass/client.get_cargo`가 못 찾음·통신 오류·인증 오류를 구분하지 않음.
7. `REQUIRED_COLUMNS`의 '재질 구분': 탭 4는 유리제·도자기제·법랑·옹기류일 때만 필수로 본다. 필수 14칸에서 뺄지 결정 필요.
8. 홈 화면 해외제조업소 개수를 화주로 거르기(`list_factories(shipper_id=)`는 준비됨).
9. 탭 합치기 때 업소코드 찾기를 '드라이브에서 한 번에 뽑기' 단계로 옮기기(지금은 판단 때 돌아서 첫 새로고침이 느림).
10. `AGENTS.md` 소유표: 기능 2는 KHS로 적혀 있으나 12/04부터 LSY도 수정 중이다. 반영할지 결정 필요.

**JUJ 요청(기업 설정 키)**
11. `judge_primary_key`: 판단 기준 칸(모델/실적번호). 지금은 행 모양을 보고 자동으로 정한다.
12. `history_diff_column`: 검역이력 '구분' 칸. 지금은 자동(`groupDiff.shipperDiffColumn`)이다.

**결정 필요**
13. 이미 만료된 실적·업소코드에도 메일을 보낼지(지금은 화면에만 표시).
14. 품목사항 단건 버튼도 만료 실적 행을 막을지(ZIP은 이미 막음).
15. 시연용 `samples/mfds/*.json`(가상 공장)을 운영에서 끌지.
16. 만료 알림 메일은 실제로 보내 본 적이 없다. 발신 계정이 정해진 뒤 시험해야 한다.
17. 검역이력 '엑셀처럼 수정'이 구글 시트를 직접 고치는 뜻이면 시트 → 프로그램 읽기가 새로 필요하다. 지금은 A1 체크박스만 읽고, 다음 반영 때 시트를 덮어쓴다.

## 5. 운영 메모 (사용자 PC)

- 판정 규칙이 바뀐 뒤(예: 12/05 성적서 비고의 깊이 읽기) 기존 실적에 반영하려면 **탭 2 '다시 가져오기' → 새로고침**을 한다.
- 새 PC에서는 탭 2 '드라이브에서 가져오기'를 먼저 한 번 해야 재질·실적이 채워진다.
- B사 색상 칸은 비어 있으면 성적서 검체 색으로 채운다(확인 필요). 이 때문에 신고건 묶음이 바뀔 수 있다.

## 6. 머지 뒤 확인 명령

```bash
cd backend && pytest && ruff check .
cd frontend && npm run typecheck && npm run lint && npm run build
```
12/05 LSY 브랜치 결과: pytest 716 통과(a0_reader 제외) / a0_reader `test_missing_field_filled_by_ai_only` 1개 실패(**dev에서도 같은 실패, KHS 영역, 이 PR과 무관**) / ruff·typecheck·lint·build 통과.

## 7. 12/07 추가 (dev 탭 간소화 받은 뒤)

- 판단·수정: 문제 칸만 칠함(행 전체 빨강 없앰), 앞 ⚠ 유지
- 검역이력 '구분' 칸: 화주 설정 `folder_search_basis`로 고정(PC마다 다르던 문제)
- 신고건 순서 모선 → 제조업소 → 재질, 행 순서는 `folder_search_basis`(또는 `sort_by`) — **신고건 번호가 바뀔 수 있음**
- 품목사항: 버튼 한 줄(`ItemSheetPanel` `actions` prop), 행 순서 = 신고건 안 순서
- 자세한 표: [PR_1204.md](PR_1204.md) '12/07 추가'
