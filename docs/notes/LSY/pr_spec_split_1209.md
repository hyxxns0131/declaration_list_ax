# PR 메모 — 세트 상품 재질 구분별 행 나누기 (KHS 요청 12/09, LSY)

> 다음 PR 본문에 이 내용을 그대로 옮긴다. 커밋: c94c6a2 (+ ⋮⋮ 손잡이 3ee84e6는 별도 항목)
> 제안서 3번(재질·실적 판단) · [신규] · 담당 LSY

## 1. 무엇을 했나 (한 줄)
B사 BABY RANGE처럼 성적서에서 부위마다 재질 구분이 다르게 나오는 세트 상품(재질 구분 'A / B')을, 화주 설정이 켜져 있을 때 **재질 구분마다 한 행으로 나눈다.**

## 2. 언제 나누나 (세 조건 모두)
1. 화주 설정 `split_row_by_spec_class` = true
   - **이 키는 아직 dev에 없음** — KHS님이 JUJ님께 요청함. 키가 없으면 false로 보고 지금과 똑같이 동작한다(코드 변경 없이 키만 넣으면 켜짐).
2. 그 행의 재질 구분이 'A / B'처럼 둘 이상으로 나옴(기존 `_spec_from_reports`의 '제품명 속 이름의 검체' 결과)
3. 재질 구분 칸에 담당자 확정 값(final_value)이 없고, 승인된 행이 아니고, 담당자가 [하나로 합치기]를 고른 행이 아님

## 3. 나눈 결과 (예시 숫자는 설명용)
| 칸 | 첫 행(원래 행) | 둘째 행(짝 행) |
|---|---|---|
| row_id | 그대로 | `<원래 id>-s2` (셋째면 -s3) — 늘 같은 id라 다시 판단해도 늘지 않음 |
| parent_row_id | 없음 | 원래 행 id ← **KHS님 PL 합계 검사에서 한 번만 세는 데 사용** |
| 신고건·B/L·모선·제조사·재질·실적번호·색상 | 그대로 | 첫 행과 같음(칸 복사) |
| 재질 구분 | 깊이 2.5cm 이상 | 깊이 2.5cm 미만 (노란 확인 칸, 근거 = 성적서 검체) |
| 영문 제품명 | `… BABY) - BOWL` | `… BABY) - PLATE·SPOON` (성적서 검체 부위 → 영문, 볼→BOWL 표 재사용) |
| 입수·카톤 수 | 세트 수 | 세트 수(같게) |
| 가격(수출국)·가격(USD)·순중량 | 원래 값 | 0 |
| 비고 | ⚠️ 세트 나눔: 재질 구분별 N행으로 나눔 — 확인 필요 | 같음 |

- 수량·금액·중량은 **임시 규칙**이다(KHS 12/09). SAMC 답이 오면 `a3_judge/spec_split/service.py`의 `split_amounts()` **한 함수만** 고치면 된다.
- 구성품마다 성적서 재질이 다르면 재질은 그대로 두고 비고에 "구성품마다 성적서 재질이 다름(재질은 그대로 둠)"을 붙인다(LSY 결정 12/09).
- 둘째 행에 담당자가 고친 값(final_value)은 다시 판단할 때도 그대로 둔다(AGENTS 0-5).

## 4. 다시 판단할 때 (늘 같은 결과)
- 판단 전에 지난 나누기를 걷어 낸다(`unsplit`: 붙인 ' - 구성품', 나눈 재질 구분, 비고 줄) → 판단 → 나눌 행이면 다시 나눈다.
- 짝 행만 다시 판단해 달라고 와도 원래 행을 같이 판단해 짝 행을 새로 만든다(짝 행 혼자 판단하면 또 나뉘므로).
- **짝 행은 '같은 모델 지난 이력'으로 쓰지 않는다**(`history_lookup/lookup.find_past`). 안 막으면 원래 행이 짝 행의 구분·영문명을 베낀다(테스트로 확인함).

## 5. 화면
- 짝 행 맨 앞에 `└` (전체 등록 사항 표·검역이력 표). 마우스를 올리면 "위 행과 한 세트".
- 전체 등록 사항 표에서 세트 행의 X → 팝업: **[하나로 합치기] / [세트 전체 지우기] / [취소]**
  - 하나로 합치기: 짝 행을 지우고 원래 행만 남김. 이 행은 다시 나누지 않음(PC `DATA_DIR/spec_split_off.json`에 기억).
  - 세트 전체 지우기: 원래 행과 짝 행 모두 지움(승인 행이 있으면 거부).
- 검역이력 표에는 원래 X가 없어서 `└`만 넣었다.

## 6. 바뀐 파일
| 파일 | 내용 | 담당 |
|---|---|---|
| `backend/app/a3_judge/spec_split/service.py` (신규) | 나누기 규칙, `split_amounts`, `unsplit`, 영문 구성품 이름 | LSY |
| `backend/app/a3_judge/spec_split/store.py` (신규) | [하나로 합치기] 고른 행 기억(PC 파일) | LSY |
| `backend/app/a3_judge/spec_split/actions.py` (신규) | 합치기·세트 지우기 — **a1 공개 함수 `delete_row`·`rejudge`만 호출** | LSY |
| `backend/app/a3_judge/spec_split/tests/test_spec_split.py` (신규) | 테스트 6개 | LSY |
| `backend/app/a3_judge/pipeline/judge_batch.py` | 판단 앞뒤로 걷어 내기·나누기, 짝 행을 이력에서 뺌 | LSY |
| `backend/app/a3_judge/pipeline/service.py` | 여러 화주 판단 때 짝 행도 돌려줌 | LSY |
| `backend/app/a3_judge/pipeline/judge_row.py` | 성적서 검체 (부위, 구분) 뽑기를 함수로 나눔(`_spec_items`·`_named_items`·`set_spec_parts`), 동작 같음 | LSY |
| `backend/app/a3_judge/history_lookup/lookup.py` | 짝 행은 지난 이력으로 안 씀 | LSY |
| `backend/app/a3_judge/router.py` | `POST /judge/spec-split/{row_id}/merge` · `/delete-set` | LSY |
| `frontend/components/judge/SpecSetDialog.tsx` (신규) | X 팝업 | LSY |
| `frontend/components/judge/DeclarationRowsTable.tsx`, `FinalEditTable.tsx` | `└` 표시 | LSY |
| `frontend/app/judge/page.tsx`, `lib/api/judge.ts`, `lib/text/judge.ts` | 팝업 연결·API·문구 | LSY |

- **다른 사람 코드는 안 고쳤다.** a1(KHS)은 판단 함수가 돌려준 행을 그대로 저장하므로 짝 행도 기존 흐름으로 저장된다. `HistoryRow.parent_row_id`는 이미 core 스키마에 있던 칸(지금까지 아무 데서도 안 씀)을 쓴다.

## 7. API
| 메서드·경로 | 설명 |
|---|---|
| `POST /judge/spec-split/{row_id}/merge` | 원래 행·짝 행 어느 id든 → 짝 행 지우고 원래 행 다시 판단. 응답 `{row_id, removed}` |
| `POST /judge/spec-split/{row_id}/delete-set` | 세트 전체 지우기. 응답 `{removed}` |

## 8. 확인 방법
- `cd backend && pytest app/a3_judge/spec_split` — 6개
  1. 스위치 끔 → 1행(재질 구분 'A / B' 그대로)
  2. 스위치 켬 → 2행(구분·영문명·짝 표시·수량·금액·중량)
  3. 다시 판단해도 2행(3행 안 됨), 원래 행 영문명 '- BOWL' 그대로
  4. 재질 구분 확정 값 있음 / 승인 행 → 안 나눔
  5. [하나로 합치기] 고른 행 → 안 나눔
  6. 합치기 뒤 다시 판단 → 영문명 ' - BOWL' 떼고 재질 구분 'A / B'로 돌아옴
- 전체 `pytest`: 실패 1개는 원래 있던 KHS 테스트(`test_missing_field_filled_by_ai_only`), 이 변경과 무관
- `ruff check`, `npm run typecheck`, `npm run build` 통과
- 화면(스위치가 생긴 뒤): B사 BABY 세트 행이 두 줄 + `└`, X → 팝업, 합치기 뒤 한 줄로

## 9. ⚠ PM(KHS)님 확인 필요
1. **서류 다시 만들기(rebuild_all·rebuild_bl) 때 짝 행이 지워질 수 있음.** 짝 행은 서류에서 만든 행이 아니라 '서류에 없는 행'으로 보인다. 담당자가 고친 값이 없으면 지워졌다가 다음 판단 때 다시 생기지만, 고친 값이 있으면 '설정 변경 — 확인 필요'로 남는다. `parent_row_id`가 있는 행은 rebuild에서 건너뛰게 할지 결정 부탁(a1 코드라 안 고침).
2. **스위치를 껐을 때 이미 나뉜 짝 행은 남는다.** 지우기는 담당자가 X 팝업으로 하게 뒀다. 자동으로 지울지 결정 부탁.
3. **PL 합계 검사:** 짝 행의 입수·카톤은 세트 수 그대로라, `parent_row_id`가 있는 행은 한 번만 세 주셔야 합계가 맞다(요청하신 대로).
4. 품목사항 엑셀: 수량 = 카톤 수라 짝 행도 세트 수로 들어간다. 과세가격은 짝 행 0. SAMC 답 오면 `split_amounts`와 같이 확인 필요.

## 10. 열린 질문 (SAMC)
- 세트를 나눌 때 수량·금액·중량을 실제로 어떻게 적는지(지금 임시 규칙)
- 구성품 이름을 영문명 뒤에 붙이는 표기('- BOWL')가 실무와 맞는지
