# 규칙 버전 마지막 날 수정 — JUJ 보완 (2026-12-04)

기준: HS 결정 12/04 — 마지막 날은 필수(비우면 오늘), 고칠 때는 원본을 고치거나 지우지 않고 수정 줄만 추가, 화면에 최신 마지막 날과 "N일 수정: 종료일 X → Y" 표시, PC 보관 기록도 같은 방식, rule_since·기존 행·신고건·final_value 유지.

## 1. 누가 무엇을 만들었나
| 부분 | 담당 | 위치 |
|---|---|---|
| 마지막 날 필수(화면 기본 오늘, 비면 백엔드가 오늘) | KHS | `a4_settings/router.py` save, `ShipperManager.tsx` |
| Supabase 버전 수정 줄(`kind='end_fix'`, `corrects`), 추가 전용 권한 | KHS | 마이그레이션 `20261204010000_rule_versions_end_fix.sql` |
| core `fix_valid_to`·`with_fixes`(최신 값·처음 값·수정 이력) | KHS | `core/storage/rule_versions.py` |
| `POST …/rule-versions/{vid}/valid-to`, `fix_end`, 화면 `FixEnd` 버튼 | KHS | router·versions/service·RuleVersionViewer |
| 수정 이력 한 줄씩 표시 `12/4 수정: 종료일 12/10 → 12/12`(최신 먼저) | **JUJ** | `RuleVersionViewer.tsx` `FixLines`, `lib/text/settings.ts` `fixLine` |
| PC 보관 기록(시작일 미상·신규 화주) 수정 줄 | **JUJ** | `versions/held_fixes.py`, `fix_held_end`, `POST …/rule-versions/held/{key}/valid-to`, `HeldFixEnd` |

JUJ 변경은 KHS 코드(core·마이그레이션·`fix_end`·`fix_valid_to`)를 고치지 않는다. KHS가 쓴 화면 코드에서 바꾼 곳은 `FixEnd` 안의 이력 문단 1곳뿐이다(`TX.fixHistory` 한 줄 이어 붙이기 → `FixLines` 한 줄씩).

## 2. PC 보관 기록 수정 줄 (JUJ)
- 보관 원본 `DATA_DIR/rule_versions_held.jsonl`은 그대로 둔다. 수정은 `DATA_DIR/rule_versions_held_fixes.jsonl`에 덧붙이기만 한다. 한 줄은 `{key, shipper_id, valid_to, created_at}`로 날짜만 담는다.
- 보기 모양은 core `with_fixes`와 같다. 다만 수정 줄마다 `local: true`가 붙는다.
  - `valid_to` = 최신 값
  - `valid_to_original` = 처음 값
  - `valid_to_fixes[{valid_to, created_at, local}]` = 수정 이력
- 검사
  - 비우기 불가, YYYY-MM-DD
  - 시작일을 아는 기록은 시작일 이후(당일 허용), 시작일 미상이면 형식만
  - 지금 값과 같으면 기록 없이 `unchanged`
- **저장 완료로 보이지 않게:** 응답은 `{ok, valid_to, local: true}`이다. 화면은 줄마다 "이 PC에만 · Supabase 연결 대기"를 붙이고, 완료 안내도 "이 PC에만 기록됐고 Supabase에는 아직 올라가지 않았습니다"로 보인다.
- 비어 있던 마지막 날을 나중에 채우기: 처음 값이 없으면 "종료일 미입력 → 12/20"으로 보인다.

## 3. KHS 요청 (연결 대기)
1. **보관 기록을 Supabase로 올릴 때 수정 줄도 함께:** 시작일 미상·신규 화주 기록을 올리는 core 변경(기존 요청) 때 `rule_versions_held_fixes.jsonl`의 그 기록 줄을 순서대로 `end_fix`로 추가해 주세요. `corrects` = 올라간 버전 id, `created_at`은 PC 시각을 그대로 쓰거나 `changed`에 남겨 주세요. 올린 뒤 PC 줄 정리 방식(지우기 대신 표시)도 정해야 합니다.
2. **`fix_valid_to` 연결 실패:** 지금은 PC에 보관하지 않고 실패 이유만 돌려준다. 화면은 이유를 보여 주고 저장 완료로 보이지 않는다. 그대로 둘지 확인 부탁드립니다.
3. **이력 표시 형식:** `TX.fixHistory`는 화면에서 더는 쓰지 않는다. 지워도 되는지 확인 부탁드립니다(KHS가 쓴 문구라 남겨 둠).

## 4. 확인 범위
- 자동 테스트: `versions/tests/test_held_end_fix.py` 11개
  - 원본 그대로·덧붙이기만
  - 보기 모양
  - 비우기·형식·시작일 검사
  - 같은 날짜·없는 기록·다른 화주
  - 비어 있던 값 채우기
  - Supabase 버전은 core로만
  - rules_since·행·설정 그대로
  - API
- 분리된 데모 화면: 별도 작업 폴더, 임시 DATA_DIR, Supabase를 막고 `fix_valid_to`를 메모리 가짜로 둠
  - 과거 버전 2번, 보관 기록 2번 고친 뒤 다시 열어 유지됨
  - 보관 원본 `valid_to`는 그대로 None
- 실제 Supabase에는 쓰지 않았다. KHS 마이그레이션이 실제 표에 적용됐는지는 이쪽에서 확인하지 않았다.
