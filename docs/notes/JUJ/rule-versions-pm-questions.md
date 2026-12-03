# 규칙 버전 관리 · 이전 규칙 기간 행 보존 — 현황과 변경 요청 (JUJ, 2026-12-03)

기준: AGENTS.md 5-6 + 규칙 버전 관리 기준 확정(12/03).
JUJ 담당 영역(a4_settings, settings 화면)만 고쳤다. KHS·LSY 파일은 고치지 않았고, 필요한 변경은 아래 요청으로 적었다.
**전체 적용 완료가 아니다.** 과거 행 보호는 설정 저장 경로에만 들어가 있다(3장).

## 1. 확정 기준별 현황

| # | 기준 | JUJ 반영 | 남은 것(담당) |
|---|---|---|---|
| 1 | 새 규칙 시작 = 설정 저장 성공 시각, 시·분·초·시간대 보존 | 설정 항목 `rules_since`에 저장(실제로 규칙이 바뀐 저장에서만) | Supabase `valid_from`이 `date`라 날짜만 올라감 → KHS ④-A |
| 2 | 종료 날짜는 사용자 설정 | 규칙 설정 [저장] 옆 "지금 규칙 종료 날짜". 형식·시작일 이후인지 저장 전 검사(틀리면 422, 설정도 저장 안 함) | 기록 뒤 채우기·고치기는 불가(2장) |
| 3 | 최초 규칙: 시작일 미상으로 보관, 임의 날짜·건너뛰기 금지 | 규칙 전체·바뀐 설정·마지막 결과물을 PC 임시 보관(`DATA_DIR/rule_versions_held.jsonl`, `start_unknown=true`), 버전 보기 화면에 표시 | Supabase 지원·전송 → KHS ④-B |
| 4 | 신규 화주도 지원, 내부 ID ≠ 표시 가명, 실명 없음 | 내부 ID(`S0003`)·표시 가명(`C사`) 따로 PC 임시 보관. `display_name`·`shipper_id`·`mask_names` 제외, 통관고유부호 없음, core `mask_screen` 적용 | Supabase 지원·전송 → KHS ④-C |
| 5 | 이전 기간 행은 새 규칙으로 재판단 안 함 | 설정 저장 뒤 전체 재계산 제거. 기간 판정 공개 함수 준비 | 새로고침·재판단·재읽기·재묶기 → KHS ①~③, LSY |
| 6 | 변경 직전 이전 규칙 전체·변경 내용·마지막 결과물 한 번 보관 | 구현(재계산 전 기록, 결과물은 LSY `snapshot()` 재사용, 같은 설정 재저장은 기록 없음) | — |
| 7 | final_value 유지 | 기록·보기는 행을 읽기만 함, 설정 저장이 행을 다시 계산하지 않음 | 다른 경로는 KHS·LSY 반영 후 확인 |
| 8 | PM core 재사용, 기록 실패해도 설정 저장 계속 | Supabase 기록은 core `save_version`만. 실패·보관·결과물 오류에도 설정 저장은 끝남 | — |

## 2. 종료 날짜와 insert-only

- 한 기록 = **방금 끝난 규칙 기간**이며, 규칙을 바꾸는 저장 때 한 번만 추가된다. 끝나는 기간의 종료 날짜는 **그 저장 요청에 같이 받아** 기록에 넣는다.
- 비워 두면 `valid_to = null`(미정). 표가 추가만 되므로 **나중에 채우거나 고칠 방법은 없다** → 필요하면 별도 방식 협의(KHS ⑤).
- PC 임시 보관 기록도 같은 방식으로 종료 날짜를 받는다.

## 3. 경로별 과거 행 보호 현황

행·신고건에는 지금 규칙 기간을 가를 정보가 없다(`history_rows.updated_at`은 저장마다 바뀜, `HistoryRow`·`Declaration`에 기간 칸 없음). 신고일·반입일로 추정하지 않는다.

| 경로 | 파일·함수 | 담당 | 현황 |
|---|---|---|---|
| 설정 저장 뒤 재계산 | `a4_settings/router.py` `save` | JUJ | **적용** — `rebuild_all` 호출 제거, 응답 `applies_to: "new_rows"` |
| 재판단(새로고침·탭 4·등록 변경·칸 수정·검수 해결) | `a1_history/rows/service.py` `rejudge` 및 호출처 | KHS | 미적용 |
| 서류 재읽기·추가 업로드·폴더 B/L 지정 | `a1_history/rows/service.py` `rebuild_bl` 및 호출처 | KHS | 미적용 |
| 사람이 정한 신고건·옮기기·합치기 | `a1_history/groups/service.py` `apply_overrides`·`move`·`merge` | KHS | 미적용 |
| 신고건 자동 재묶기·기간별 묶음 | `a3_judge/grouping/service.py` `recompute`, `keys.py`, `split.py` | LSY | LSY 브랜치 반영 전달받음 — dev 미반영, JUJ 통합 검증 전(6장) |
| 과거 신고건 품목사항 | `a3_judge/item_sheet/*` | LSY | 미적용 — 당시 규칙 조회 `rules_at` 구현 전(4장) |
| 새로고침의 유니패스 값 갱신 | `rows/service.py` `refresh` | KHS | PM 결정 대기(외부 사실) |

## 4. JUJ 공개 함수와 남은 JUJ 작업

`backend/app/a4_settings/engine/service.py` (구현 완료, 행에 `rule_since` 칸이 생기면 수정 없이 동작)

| 함수 | 하는 일 |
|---|---|
| `current_rules_since(shipper_id)` | 지금 규칙 기간 시작 시각. 바꾼 적 없으면 None |
| `row_rule_since(row)` | 행의 기간. 칸이 없거나 비면 None |
| `in_current_period(shipper_id, row, current=…)` | 지금 기간 행인지 |
| `split_by_period(shipper_id, rows)` | (지금 기간, 이전 기간), 순서 유지 |
| `period_key(row)` | 묶음 키용 기간 값. 기록 전 기간은 "" |

**구현 전:** `rules_at(shipper_id, since)` — 과거 기간의 당시 규칙 조회. 인터페이스를 KHS·LSY와 확정한 뒤 구현한다.
당시 규칙을 찾지 못하면 현재 규칙으로 대신하지 않고 "당시 규칙 확인 필요"로 보류하는 연결(LSY 품목사항)도 남아 있다.

**구현 전:** PC 임시 보관 기록(`rule_versions_held.jsonl`)을 Supabase로 중복 없이 보내는 코드 — KHS ④ 반영 뒤.

기간 없는 기존 행의 해석: 화주 `rules_since`가 없으면 초기 현재 기간, 있으면 이전 기간으로 보존. 자동으로 새 기간에 배정하지 않는다.

테스트: `backend/app/a4_settings/versions/tests/test_periods.py`. 미해결 경로는 xfail(strict=True) 3개로 남겼다(알려진 미해결 문제이며 해결된 것이 아니다).
- `test_rejudge_after_change_keeps_old_rows` (KHS `rejudge`)
- `test_regroup_after_change_keeps_old_declarations` (LSY `recompute`)
- `test_rows_of_different_periods_not_in_one_declaration` (KHS `rule_since` + LSY 묶음 키)

## 5. KHS 변경 요청 — 규칙 버전 관리 / 과거 행 보존

### ① 행·신고건에 규칙 기간 기록
- `core/schema/history.py` `HistoryRow`에 `rule_since: str | None = None` (행 JSON에 저장, 표 변경 불필요)
- `core/schema/declaration.py` `Declaration`에 `rule_since: str | None = None`
- `a1_history/rows/build.py` `build_rows`: 새 행에 `current_rules_since(shipper_id)` 기록
- 같은 파일 `merge_with_existing`: 기존 행의 `rule_since` 유지
- `a1_history/rows/service.py` `create_manual_row`: 새 행에 지금 기간 기록
- 기존 데이터는 신고일·반입일로 추정하거나 자동으로 새 기간에 배정하지 않음(해석은 4장)

### ② 과거 행 재판단·재생성 방지
- `rows/service.py` `rejudge`: 이전 기간 행 제외(`split_by_period`). 호출처 `refresh`, `patch_cell`, `a1_history/fill`, `a1_history/review`, `a3_judge/router.py`, `a2_registry/router.py`
- `rebuild_bl`: 이전 기간 행이 있는 B/L은 새 규칙으로 다시 만들지 않고 이유를 돌려줌. 호출처 `process_upload`, `reread_shipment`, `assign_folder_bl`, `rebuild_all`
- final_value와 과거 판단 결과 유지

### ③ 사람이 정한 신고건 유지
- `a1_history/groups/service.py` `apply_overrides`: 과거 묶음 유지
- `move`·`merge`: 다른 기간 행을 한 신고건으로 합치면 거부(409)

확인: `test_periods.py` xfail이 의도한 이유로 통과하는지 본 뒤 xfail 제거. 추가로 재읽기 시 기간 보존, 과거 행 재생성 방지, move/merge 기간 혼합 거부 테스트 필요.

### ④ core·Supabase 지원 (`supabase/migrations`, `core/storage/rule_versions.py`)
- **A. 시작 시각**: 날짜·시·분·초·시간대 보존해 저장·조회
- **B. 시작일 미상**: 시작 시각 null 허용과 "시작일 미상" 표시. 임의 날짜·첫 기록 건너뛰기 금지
- **C. 신규 화주**: `S0003` 등도 기록. 내부 ID와 표시 가명(`C사` 등) 구분, 가명 형식은 등록 가능 형식(약칭 `^[A-Z]{1,3}$` + 사)과 맞춤. 실명·통관고유부호 기록 안 함
- 반영 뒤 PC 임시 보관 기록을 중복 없이 Supabase로 보내는 연결 필요(JUJ)

### ⑤ 추가 협의
- 미입력 종료 날짜를 나중에 채울 필요가 있으면 별도 방식(insert-only)
- 조회 0건과 연결·로그인 실패 구분(지금 화면은 "기록 없음"으로 단정하지 않음)
- 과거 행의 유니패스 반입 상태 등 외부 사실 갱신 여부
- `frontend/lib/nav.ts`에 "규칙 버전 보기 `/settings/versions/`" 메뉴(지금은 규칙 설정 화면 링크로만)
- 과거 품목사항용 `rules_at(shipper_id, since)` 인터페이스 함께 확정

## 6. LSY 연결 상태

LSY가 아래를 LSY 브랜치에 반영했다고 전달받았다. `origin/LSY`에 해당 커밋(24f2f29)이 있는 것은 확인했으나 **dev에는 아직 없고, JUJ 함수 연결과 통합 동작은 검증하지 않았다.**
- 이전 기간 행 자동 재묶기 제외
- 과거 신고건 번호·상태 유지, 번호 재사용 방지
- 묶음 키에 기간 포함
- snapshot의 표시 가명과 내부 ID 구분

남은 것: 팀원 코드 통합 뒤 `test_periods.py` xfail 제거 여부 확인, 과거 품목사항에서 당시 규칙이 없으면 "당시 규칙 확인 필요"로 보류하는 연결.
