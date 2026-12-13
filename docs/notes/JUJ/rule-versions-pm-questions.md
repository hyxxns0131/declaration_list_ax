# 규칙 버전 관리 · 이전 규칙 기간 행 보존 — 현황과 변경 요청 (JUJ, 2026-12-04 갱신)

기준: AGENTS.md 5-6 + 규칙 버전 관리 기준 확정(12/03).
JUJ 담당 영역(a4_settings, settings 화면)만 고쳤다. KHS·LSY 파일은 고치지 않았고, 필요한 변경은 아래 요청으로 적었다.
**전체 적용 완료가 아니다.** 재판단·서류 재읽기·사람이 정한 신고건 경로와 과거 품목사항 연결이 남아 있다(3장).

## 1. 확정 기준별 현황

| # | 기준 | 반영 | 남은 것(담당) |
|---|---|---|---|
| 1 | 새 규칙 시작 = 설정 저장 성공 시각, 시간대 보존 | JUJ: 설정 항목 `rules_since`(실제로 규칙이 바뀐 저장에서만, 12/04부터 마이크로초까지 — 같은 초 두 번 저장해도 기간이 겹치지 않음) | Supabase `valid_from`이 `date`라 날짜만 올라감 → KHS ④-A |
| 2 | 종료 날짜는 사용자 설정 | JUJ: 규칙 설정 [저장] 옆 입력, 형식·시작일 이후 검사(틀리면 422, 설정도 저장 안 함) | 기록 뒤 채우기·고치기 불가(2장) |
| 3 | 최초 규칙: 시작일 미상으로 보관 | JUJ: PC 임시 보관(`DATA_DIR/rule_versions_held.jsonl`), 버전 보기 화면 표시 | Supabase 지원·전송 → KHS ④-B |
| 4 | 신규 화주 지원, 내부 ID ≠ 표시 가명 | JUJ: 내부 ID·표시 가명 따로 PC 임시 보관, 실명·통관고유부호 없음 | Supabase 지원·전송 → KHS ④-C |
| 5 | 이전 기간 행은 새 규칙으로 재판단 안 함 | JUJ: 설정 저장 뒤 전체 재계산 제거, 기간 판정 함수·`rules_at`. KHS: 행 `rule_since` 기록. LSY: 과거 신고건 보존·기간별 묶음 | 재판단·재읽기·사람이 정한 신고건 → KHS ②③, 과거 품목사항 → LSY |
| 6 | 변경 직전 이전 규칙 전체·변경 내용·마지막 결과물 한 번 보관 | JUJ: 구현(결과물은 LSY `snapshot()`) | — |
| 7 | final_value 유지 | 설정 저장·버전 기록·`rules_at`은 행을 쓰지 않음 | 다른 경로는 KHS ②③ 뒤 확인 |
| 8 | PM core 재사용, 기록 실패해도 설정 저장 계속 | JUJ: core `save_version`만 사용 | — |

## 2. 종료 날짜와 insert-only

- 한 기록 = 방금 끝난 규칙 기간. 규칙을 바꾸는 저장 때 한 번만 추가되므로, 끝나는 기간의 종료 날짜는 그 저장 요청에 같이 받는다.
- 비워 두면 `valid_to = null`. 표가 추가만 되므로 나중에 채우거나 고칠 방법은 없다 → 필요하면 별도 방식 협의(KHS ⑤).

## 3. 경로별 과거 행 보호 현황

| 경로 | 파일·함수 | 담당 | 현황 |
|---|---|---|---|
| 행·신고건 규칙 기간 기록 | `core/schema` `HistoryRow`·`Declaration.rule_since`, `rows/build.py` `build_rows`, `rows/service.py` `create_manual_row` | KHS | **반영**(c55d1b0, dev). 재읽기 병합(`merge_with_existing`)은 기존 행을 복사해 `rule_since` 유지 |
| 설정 저장 뒤 재계산 | `a4_settings/router.py` `save` | JUJ | **반영** — `rebuild_all` 호출 제거 |
| 신고건 자동 재묶기·기간별 묶음·결과물 가명 | `a3_judge/grouping/period.py`·`service.recompute`·`split.py`, `snapshot` | LSY | **반영**(24f2f29, dev #45) — 과거 신고건 번호·상태 유지, 다른 기간 따로 묶기 |
| 재판단(새로고침·탭 4·등록 변경·칸 수정·검수 해결) | `a1_history/rows/service.py` `rejudge` 및 호출처 | KHS | **미반영** — 테스트 xfail 1개 |
| 서류 재읽기·추가 업로드·폴더 B/L 지정 | `a1_history/rows/service.py` `rebuild_bl` 및 호출처 | KHS | **미반영** — `rule_since`는 유지되지만 과거 행 칸 값을 새 규칙으로 다시 채움 |
| 사람이 정한 신고건·옮기기·합치기 | `a1_history/groups/service.py` `apply_overrides`·`move`·`merge` | KHS | **미반영** |
| 과거 신고건 품목사항 | `a3_judge/item_sheet/service.py:35`, `bulk.py:157·188`, `google_sheet.py:116` | LSY | **미연결** — 지금 규칙(`get_rules`)만 읽음. `rules_at` 준비됨(4장) |
| 새로고침의 유니패스 값 갱신 | `rows/service.py` `refresh` | KHS | PM 결정 대기(외부 사실) |

테스트 `backend/app/a4_settings/versions/tests/test_periods.py`: 6개 통과, xfail(strict) 1개 `test_rejudge_after_change_keeps_old_rows`(KHS `rejudge`, 알려진 미해결). 나머지 2개 xfail은 KHS·LSY 반영 뒤 KHS가 c55d1b0에서 지웠다.

## 4. JUJ 공개 함수 (`backend/app/a4_settings/engine/service.py`, 다른 영역은 여기서만 import)

| 함수 | 하는 일 |
|---|---|
| `current_rules_since(shipper_id) -> str \| None` | 지금 규칙 기간 시작 시각. 바꾼 적 없으면 None |
| `row_rule_since(row) -> str \| None` | 행의 기간 |
| `in_current_period(shipper_id, row, current=…) -> bool` | 지금 기간 행인지 |
| `split_by_period(shipper_id, rows)` | (지금 기간, 이전 기간), 순서 유지 |
| `period_key(row) -> str` | 묶음 키용 기간 값. 기록 전 기간은 "" |
| **`rules_at(shipper_id, since, user_token=None) -> RulesAt`** (12/04) | 규칙 기간 `since`(행·신고건 `rule_since`)에 실제로 적용되던 규칙 전체 |

### rules_at 사용법
```python
from app.a4_settings.engine.service import rules_at

r = rules_at(decl.shipper_id, decl.rule_since, user_token=token)  # token = request.state.session["remote_token"]
if r.ok:              # status: current | past
    settings = r.rules  # ShipperSettings (get_rules와 같은 모양)
else:                 # 보류. 지금 규칙으로 대신 만들지 않는다
    reason = r.message  # "당시 규칙 확인 필요: …"
```
- 인자: `shipper_id` = 내부 화주 id(A·B·S0003…), `since` = `rule_since` 그대로(None = 규칙 기록 전 초기 기간), `user_token` = 없으면 Supabase는 보지 않음.
- 반환 `RulesAt`: `status`, `rules`(ok일 때만), `source`(current·ledger·held·supabase), `since`, `current_since`, `message`, `detail`(후보 버전 id·빠진 키·보관함 건수). 예외를 던지지 않고, 어디에도 쓰지 않는다.

| status | 뜻 | rules |
|---|---|---|
| `current` | 지금 기간(since=None이고 규칙을 바꾼 적 없으면 초기 기간 = 지금) | 지금 규칙 |
| `past` | 과거 기간, PC 기록에서 시작 시각이 정확히 일치 | 당시 규칙 |
| `not_found` | 찾을 곳을 다 봤는데 없음(초기 기간·신규 화주는 Supabase에 있을 수 없음) | 없음 |
| `not_found_or_unreachable` | Supabase가 빈 값 — 0건인지 조회 실패인지 core가 구분 못 함 | 없음 |
| `unavailable` | PC에 없고 Supabase를 읽을 수 없음(토큰·설정 없음) | 없음 |
| `date_only` | Supabase 기록이 시작 날짜만 일치 — 같은 날 다른 기간일 수 있어 확정 안 함 | 없음(`detail.candidate_ids`) |
| `ambiguous` | 시작 날짜가 같은 Supabase 기록이 여러 건 | 없음 |
| `incomplete` | 기록에 규칙 일부가 없음(그 뒤 생긴 키·Supabase가 `[제외]`로 뺀 값) — 기본값으로 채우지 않음 | 없음(`detail.missing_keys`·`dropped_keys`) |

- 찾는 순서: ① PC 규칙 기간 장부 `DATA_DIR/rule_periods.jsonl`(12/04 추가, 규칙이 바뀐 저장마다 끝난 기간의 규칙을 시작 시각 그대로 남김, PC 밖으로 안 나감) → ② PC 임시 보관 기록(held) → ③ Supabase(core `list_versions`·`get_version`, 읽기만).
- 한계: 장부는 12/04 이후 바꾼 기간부터 있다. 그 전 기간은 ② 또는 ③으로만 찾고, ③은 날짜뿐이라 확정하지 않는다. core 보관함(올리지 못한 기록)은 core 공개 읽기 함수가 없어 보지 않는다(`detail.pending_count`만).

## 5. KHS 변경 요청

### ② 과거 행 재판단·재생성 방지 (미반영)
- `rows/service.py` `rejudge`: 이전 기간 행 제외(`split_by_period`). 호출처 `refresh`, `patch_cell`, `a1_history/fill`, `a1_history/review`, `a3_judge/router.py`, `a2_registry/router.py`
- `rebuild_bl`: 이전 기간 행이 있는 B/L은 새 규칙으로 칸 값을 다시 채우지 않고 이유를 돌려줌. 호출처 `process_upload`, `reread_shipment`, `assign_folder_bl`, `rebuild_all`
- final_value와 과거 판단 결과 유지
- 확인: `test_rejudge_after_change_keeps_old_rows` xfail이 의도한 이유로 통과하면 표시 제거. 재읽기 시 과거 행 보존 테스트 추가

### ③ 사람이 정한 신고건 유지 (미반영)
- `a1_history/groups/service.py` `apply_overrides`: 과거 묶음 유지
- `move`·`merge`: 다른 기간 행을 한 신고건으로 합치면 거부(409) + 테스트

### ④ core·Supabase (미반영, `supabase/migrations`, `core/storage/rule_versions.py`)
- **A. 시작 시각**: 시간대 포함 시작 시각 저장·조회 → `rules_at`의 Supabase 조회가 `date_only` 대신 정확히 맞출 수 있음
- **B. 시작일 미상**: 시작 시각 null 허용과 "시작일 미상" 표시
- **C. 신규 화주**: 내부 ID와 표시 가명(약칭 `^[A-Z]{1,3}$` + 사) 구분, 실명·통관고유부호 기록 안 함
- **D. core 보관함 공개 읽기 함수**(예: `list_pending(shipper_id)`): `rules_at`이 아직 올리지 못한 기록도 찾게
- 반영 뒤 PC 임시 보관 기록을 중복 없이 Supabase로 보내는 연결(JUJ)

### ⑤ 추가 협의
- 미입력 종료 날짜를 나중에 채우는 방식(insert-only)
- 조회 0건과 연결·로그인 실패 구분(`list_versions`·`get_version`)
- 과거 행의 유니패스 외부 사실 갱신 여부(PM)
- `frontend/lib/nav.ts`에 "규칙 버전 보기 `/settings/versions/`" 메뉴

## 6. LSY 변경 요청

- **과거 신고건 품목사항**(`item_sheet/service.py:35`, `bulk.py:157·188`, `google_sheet.py:116`): 신고건 기간이 지금 기간이 아니면 `get_rules` 대신 `rules_at(shipper_id, decl.rule_since, user_token=…)`. `r.ok`가 아니면 지금 규칙으로 대신 만들지 말고 그 신고건을 "당시 규칙 확인 필요"(`r.message`)로 보류·제외. 라우터에서 로그인 토큰을 넘겨야 Supabase까지 찾는다(없어도 PC 기록은 찾음).
- **(선택) `grouping/period.py`**: 머리말의 "JUJ 함수가 공유되면 바꾼다" — `current_rules_since` 등은 이제 dev에 있으므로 getattr 우회 대신 공개 함수를 바로 써도 된다.
- 테스트 제안: 과거 신고건 + `rules_at` past → 당시 규칙으로 작성 / `rules_at` not ok → 보류·이유 표시, 지금 규칙으로 만들지 않음.
