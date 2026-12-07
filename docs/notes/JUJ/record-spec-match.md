# 재질·실적: 재질 구분 설정 3개 — JUJ, 2026-12-07 (판단 연결은 LSY)

기업 설정 '재질·실적' 영역(행 구성 바로 아래)에 ①②③을 둔다. 설정 정의·화면·검증·저장·재조회·저장 확인 팝업·공개 함수까지 JUJ가 반영했고,
**실제 판단(a3_judge)은 아직 이 값을 읽지 않는다**(화면에 '연결 전' 표시). 아래 공개 함수로 LSY가 연결한다.

## ① 실적별 재질 구분 고정 `record_spec_overrides`
- 값: `[{record_no, model, material, spec}]`. 실적접수번호·재질 구분은 꼭, 모델명·재질은 선택(비우면 그 실적 전체).
- 화면: 실적접수번호·모델명·재질·재질 구분 표, [행 추가]·[삭제]. 재질 구분은 `getSpecOptions(shipperId)`(LSY `/judge/spec-options`)의 value를 고르거나 직접 입력. 선택지 label(공전 원문 구분)은 마우스를 올리면 보인다.
- 기본값 A사·B사 모두 `[]`. 삭제하기로 한 A사 유리 실적 예외는 넣지 않았다.
- 검증: 200줄 이내, 칸마다 200자, 모르는 칸 거절, 같은 실적·모델명·재질 줄 중복 거절. 재질 구분은 선택지 검사를 하지 않는다(직접 입력·과거 값 보존).
- 공개 함수(`app.a4_settings.engine.service`): `record_spec_overrides_of(settings) -> list[dict]`,
  `spec_override_for(settings, record_no, model="", material="") -> dict | None`
  (실적번호는 같아야 하고, 적은 모델명·재질은 그것도 같아야 함, 대소문자·빈칸 무시, 더 구체적인 줄 우선).
- **LSY 연결 요청:** `judge_row._spec`에서 재질 구분을 정하기 전에 행의 실적접수번호(·모델·재질)로 `spec_override_for`를 불러, 있으면
  그 `spec`을 쓰고 근거 `RULE`(`record_spec_overrides`, 기업 설정)로 남긴다. 담당자 확정 값(final_value)은 덮지 않는다. 694행 주석이 가리키는 그 설정이다.

### A사 선택지 제외 `spec_option_exclude` (화주 설정 파일 전용, 화면 편집 없음)
- `rules/shippers/A.json`: `["깊이 2.5cm 이상"]` → 공전 '액체를 채웠을 때 깊이가 2.5 cm 이상인 경우 …' 선택지(value '깊이 2.5cm 이상, …')를 A사 목록에서 뺀다.
- 선택지에서만 뺀다. 이미 저장된 값은 '(기존 값 · 지금 선택지에서 뺀 구분)'으로 그대로 보이고 저장된다. 과거 규칙 버전·검역이력은 건드리지 않는다.
- 공개 함수: `spec_option_excluded(settings, value) -> bool` (판단 화면의 드롭다운에도 같은 규칙을 쓰려면).

## ② 성적서 기준으로 재질 구분 짐작 `spec_from_test_limits`
- bool, A사·B사 기본 켬. 설명: "다른 근거가 없으면 성적서의 납·카드뮴 기준 수치로 재질 구분을 추정하고 '확인 필요'로 표시합니다."
- 공개 함수: `spec_from_test_limits_of(settings) -> bool`.
- **LSY 연결 요청:** `judge_row._spec_from_reports`의 `unit_conditions(...)`(납·카드뮴 기준 단위로 깊이 짐작) 단계를 이 값이 켜졌을 때만 쓰기.
  지금은 항상 짐작하므로 켬과 같다(끄기만 연결 전).

## ③ 실적 고를 때 재질 구분 비교 `record_spec_match`
| 값 | 화면 | 실적 고를 때 재질 구분 비교 |
|---|---|---|
| `inherit` (기본, A사) | 기존 규칙 따름 | `same_record_same_spec` 값 그대로(지금 동작) |
| `same` (B사) | 재질 구분이 같은 실적만 | 켬 |
| `ignore` | 재질 구분은 보지 않음 | 끔 |

- 이전 형식(12/07 초안) 호환: `null` → `inherit`, `"any"` → `ignore`. 저장할 때 새 형식으로 바꿔 두고, PC에 이전 형식이 남아 있어도 읽을 때 새 형식으로 본다(같은 뜻이면 규칙 변경으로 세지 않음).
- 근거: 'B기업실적' 시트 특이사항 "같은 재질도 제품·색상·규격 구분(깊이 2.5cm·용량 3L·가열조리용)마다 실적이 따로 있음".
- `same_record_same_spec`의 다른 동작(같은 실적 이력 행의 재질 구분 따르기, `_spec_from_same_record`)은 이 값과 상관없다.
- 공개 함수: `record_spec_match_mode(settings) -> str`, `record_spec_match_of(settings) -> bool`, `record_spec_match(shipper_id) -> bool`.
- **LSY 연결 요청:** `judge_row.py`의 `choose_record` 호출 두 곳의 `same_spec=bool(ctx.rule("same_record_same_spec", True))`를
  `same_spec=engine.record_spec_match_of(ctx.settings)`로(`from app.a4_settings.engine import service as engine`).

## 참고
- LSY `components/judge/AppliedRules.tsx`(판단 화면 '적용된 규칙')는 목록 값을 `.key`로 보여 줘, ① 표에 줄이 있으면 빈 글자로 보인다. 필요하면 `"record_no" in v ? `${v.record_no} → ${v.spec}`` 처럼 보여 주기(타입 오류는 나지 않게 맞춰 둠).
- 이 PC 화면에서 저장한 B사 설정(DATA_DIR)에 `same_record_same_spec: false`가 있다. 저장소 기본값(켬)보다 우선한다. 이번 작업은 저장된 설정을 바꾸지 않았다.
- '실적 구분 기준' 묶음(combos)의 '규격'은 아직 `same_record_same_spec`을 뜻한다(record-basis-pm-questions.md).
