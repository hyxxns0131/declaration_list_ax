# 새 화주: 첫 선적서류로 AI 설정 추천 + 필수 질문 — 로직 설계 (v2)

> 작성: KHS · 2026-12-12 · 상태: 구현(12/12, 커밋 전) · 화면 시안: `mock_first_questions_1212.png`(원본 html 같은 폴더)
> 12/12 HS 수정: ① 일반 [＋ 화주 추가]는 예전 그대로, 별도 [✦ AI로 화주 설정하기]에서만 이 흐름. ② 순서 = 드라이브 `화주/선적서류/{B/L}` 저장 → 읽기만(검역 리스트 행은 안 만듦: 새 화주는 규칙 미설정이라 행 만들기가 막힘) → AI 추천 → 질문 답·[저장]으로 규칙이 다 정해지면 `first-import`가 기존 드라이브 가져오기로 첫 선적 건을 만들고 `처리완료`로 옮김. ③ AI 흐름 화주는 남은 미설정 규칙을 공통 값(회색)으로 미리 채움.
> 근거: 12/12 팀 회의 + HS 정정(12/12 15:50): **① AI가 첫 선적서류를 최대한 읽어 화주 설정 칸을 먼저 채운다(초록) → ② 그래도 모르는데 꼭 필요한 것만 질문 카드로 묻는다.** 사용자가 직접 체크한 칸은 지금처럼 파랑, AI가 추천한 칸은 초록.
> 회의에서 KHS가 맡기로 함, 그동안 JUJ는 화주 설정을 건드리지 않음.
> 제안서 항목: 4번 기업 설정(규칙 표준화) · 1번 검역 리스트(선적서류 접수).
> 구분: [개선] 화주 추가 창 · [재사용] 드라이브 폴더·선적서류 저장·서류 판독 · [신규] AI 설정 추천·필수 질문·초록 표시

## 1. 한 줄 요약

화주 추가 창(통관고유부호·화주명 필수 + 첫 선적서류 1건) [등록] → 드라이브 폴더·서류 저장 → **AI가 서류를 읽고 화주 설정 규칙마다 추천값 + 근거 + 확신**을 낸다 → 화주 설정 화면에서 확신 높은 추천은 규칙 칸에 **초록**으로 미리 채워지고, **꼭 필요한데 AI가 모르거나 확신이 낮은 것만** 맨 위 질문 카드에 나온다 → 담당자가 확인·수정하면 **파랑**(사람 확정) → [저장].

## 2. 원칙

- **AI 값과 확정 값 분리(AGENTS 0-5)**: AI 추천은 `ai_value`(초록), 담당자가 체크·확인한 값은 `final_value`(파랑). 저장 전까지 화주 설정 파일에 들어가지 않는다.
- **근거 필수**: 추천마다 어느 서류·어느 칸을 보고 정했는지(`evidence`)를 붙인다. 근거가 없으면 추천하지 않는다.
- **코드가 AI를 검사**: AI가 낸 값은 ① 규칙 목록(`rules/catalog.json`)에 있는 키·값인지 ② 서류에서 센 사실과 맞는지 코드로 다시 본다(예: 색상 칸이 없는데 '색상별로 나누기'를 추천하면 버림). 새 규칙 키를 만들지 않는다.
- **보수적으로**: 확신이 낮거나 사실과 안 맞으면 추천하지 않고 질문 카드로 보낸다.
- **화주명 가리기**: 입력한 화주명을 가릴 이름(`DATA_DIR/mask_names.json`)에 자동으로 넣고, 가린 뒤에만 AI로 보낸다(`core/llm.py`, `core/masking.py`). 가릴 수 없으면 AI를 부르지 않는다.
- **AI 꺼짐(`LLM_ENABLED=false`)**: 코드로 센 사실만으로 추천(받는 서류·색상·부분품)하고 나머지는 질문 카드로.

## 3. 흐름

```
[화주 추가 창]  통관고유부호* · 화주명* · 첫 선적서류 1건(선택) → [등록]
   │ POST /settings/shippers (기존) → 드라이브 폴더 4개 (기존 12/11) → mask_names에 화주명 추가 (신규)
   │ POST /settings/shippers/{id}/first-docs (신규, 서류 있을 때만)
   │    ├ 서류 종류·B/L 판별 + 드라이브 '{화주}/선적서류/{B/L}' 사본 — a4 drive_folders/shipping_upload (재사용)
   │    ├ 판독 — a0_reader (재사용) → 로컬 DB documents (검역 리스트 첫 선적 건)
   │    └ AI 설정 추천 — a4_settings/onboarding.suggest() (신규) → 화주별 보관
   ▼
[화주 설정]  GET /settings/shippers/{id}/first-setup (신규)
   ├ 규칙 칸: AI 추천(확신 높음) = 초록 미리 채움 + 'AI 추천' 표시 + 근거
   ├ 맨 위 질문 카드: 꼭 필요한데 AI가 모름 / 확신 낮음 / 서로 안 맞음
   └ [저장] = 기존 PUT /settings/shippers/{id} (초록 칸도 담당자가 확인했다는 뜻으로 함께 저장)
```

## 4. AI 설정 추천 `suggest()`

### 4-1. 입력 (가린 뒤)
- 판독 결과 요약: 서류 종류, 시트 이름, 머리글(칸 이름), 품목 줄 몇 개(모델·품명·색상·수량·부분품 표시), 머리 칸(수출자·제조사·B/L·모선)
- 코드가 센 사실 `facts`: 품목 줄 수, 색상 칸 있는 줄 수, 부분품 줄 수, 세트(여러 재질 구성) 표시 줄 수
- 규칙 목록: `catalog.json`의 키·이름·선택지(값 형식)만. 화주 설정 값(A사·B사)은 보내지 않는다.

### 4-2. 출력 (JSON, Pydantic 검증)
```json
{"suggestions": [
  {"key": "group_by_color", "value": true, "confidence": "high",
   "evidence": "CI 'COLOR' 칸, 14줄 중 9줄에 BLACK·WHITE 등 색상"},
  {"key": "color_basis", "value": "내색", "confidence": "low",
   "evidence": "색상 칸이 하나뿐이라 안·바깥 구분 불가"}
],
 "unknown": ["folder_search_basis", "photo_submission_mode"]}
```
- 프롬프트: `backend/prompts/a4_settings/suggest_rules.v1.md` · 호출: `core/llm.py` `call_structured("a4_settings/suggest_rules", 1, ...)`
- 검증 실패는 1번만 다시, 또 실패하면 AI 추천 없이 코드 사실만 사용(AGENTS 7장).

### 4-3. 코드 검사 (`check(suggestion, facts)`)
| 규칙 | AI 추천을 받는 조건 |
|---|---|
| `required_docs` | 올린 서류 종류와 같을 때만(코드가 정함, AI 불필요) |
| `group_by_color`·`color_basis`·`photo_color_required` | 색상 칸 있는 줄 ≥ 50% |
| `merge_spare_parts`·`spare_same_as_model` | 부분품 줄 ≥ 1 (그래도 화주 관행이라 확신은 최대 '낮음' → 질문 카드) |
| `split_row_by_spec_class` | 세트 품목 줄 ≥ 1 |
| `product_name_with_model` | 판독 품명에 모델 코드가 같이 적혀 있을 때만 '낮음'으로 |
| 그 외 | 서류에 근거 칸이 있을 때만, 없으면 버림 |

### 4-4. 결과 나누기
- **초록(규칙 칸 미리 채움)**: 확신 high + 코드 검사 통과
- **질문 카드**: 아래 '꼭 필요한 규칙' 중 추천이 없거나 확신 low이거나 코드 검사에서 버린 것
- **기본값 그대로(표시 없음)**: 꼭 필요하지 않은 규칙 중 추천이 없는 것 → `rules/default.json`

## 5. 꼭 필요한 규칙 (`rules/first_questions.json`)

기준(회의: "필수가 빠질까 봐"): **기본값이 없거나, A사·B사 값이 서로 다른 규칙**. 이 중 AI가 초록으로 채운 것은 카드에서 빠진다.

| 규칙 | 카드 질문(예/아니요) | AI가 보통 채우는가 |
|---|---|---|
| `folder_search_basis` | 자료 폴더를 모델번호로 찾나요? (아니요 = 실적번호) | 아니요 → 늘 카드 |
| `photo_submission_mode` | 현품 사진을 신고 때마다 새로 받나요? | 아니요 → 늘 카드 |
| `one_record_per_declaration`·`split_record_by_part` | 한 신고건에 실적 여러 개 / 부품별 실적이 따로인가요? | 아니요 → 늘 카드 |
| `max_rows_per_declaration` | 신고건당 최대 행 수가 있나요? (+ 숫자) | 아니요 → 늘 카드 |
| `prefer_past_factory_code` | 서류 주소가 달라도 예전 제조사 코드를 우선하나요? | 아니요 → 카드(이전 신고 없는 새 화주는 숨김) |
| `required_docs` | 받는 서류 | 예(올린 서류) → 보통 초록 |
| `group_by_color`·`color_basis` | 색상이 다르면 신고건을 나누나요? 내색/외색? | 색상 칸 있으면 초록, 기준이 애매하면 카드 |
| `merge_spare_parts`·`spare_same_as_model` | 부분품을 본품과 한 행·같은 실적으로? | 부분품 줄 있으면 '낮음' → 카드, 없으면 숨김 |
| `product_name_with_model` | 한글 제품명에 모델명을 넣나요? | 보통 카드 |
| `color_check`·`photo_color_required` | (색상 관련) | 색상 칸 있으면 초록 |

- 새 화주 기준 질문 카드는 보통 **4~6개**(늘 카드 4개 + 상황에 따라).
- 질문 파일 모양: `{id, text, rules: {yes: {...}, no: {...}}, extra?, show_if?}` — 문구·연결을 코드에 쓰지 않는다.

## 6. 색 규칙 (화주 설정 화면)

| 상태 | 색 | 글자 표시 | 뜻 |
|---|---|---|---|
| 사람 확정 | **파랑**(지금 그대로, `colors.primary`) | — | 담당자가 직접 체크·고름 |
| AI 추천 | **초록**(`colors.ok #438167`, 바탕 `okSoft #eef6f1`) | 'AI 추천' + 근거(마우스 올리면/옆 한 줄) | 저장 전 담당자 확인 필요 |
| 답 필요 | 빨강 테두리(질문 카드) | '답 필요' | 꼭 필요한데 모름 |
| 기본값 | 회색 | '공통 기본값' | 묻지 않음 |

- 초록 칸을 담당자가 **그대로 두고 [저장]** → 확인한 것으로 보고 파랑으로 바뀜(근거 `AI 추천 확인`은 규칙 버전 기록에 남김).
- 초록 칸을 **바꾸면** 바로 파랑.
- 색만으로 구분하지 않는다: 초록 칸에는 늘 'AI 추천' 글자를 같이 보인다.
- 저장 뒤에는 초록이 없다(초록은 '아직 사람이 안 본 AI 값'만).

## 7. 백엔드 파일

| 파일 | 하는 일 | 구분 |
|---|---|---|
| `backend/rules/first_questions.json` | 꼭 필요한 규칙·질문 문구·연결 | [신규] |
| `backend/prompts/a4_settings/suggest_rules.v1.md` | AI 설정 추천 지시문 | [신규] |
| `backend/app/a4_settings/onboarding/service.py` | `facts(docs)` · `suggest(shipper_id, docs)` · `check()` · `first_setup(shipper_id)` | [신규] |
| `backend/app/a4_settings/onboarding/router.py` | `POST /settings/shippers/{id}/first-docs` · `GET /settings/shippers/{id}/first-setup` | [신규] |
| `backend/app/a4_settings/onboarding/tests/test_onboarding.py` | 9장 | [신규] |
| `backend/app/a4_settings/router.py` | onboarding 라우터 include 한 줄 | [개선] |
| `backend/app/core/mask_names.py` | `add(shipper_id, name)` | [개선] (core, PM) |

`GET first-setup` 응답:
```json
{"ai": {"group_by_color": {"value": true, "evidence": "…", "confidence": "high"}},
 "questions": [{"id": "folder", "text": "…", "rules": {...}, "why": "서류로 알 수 없음"}],
 "hidden": [{"id": "spare", "why": "부분품 줄 없음"}],
 "ai_used": true}
```

## 8. 프론트엔드 파일

| 파일 | 바뀌는 것 | 구분 |
|---|---|---|
| `components/settings/NewShipperDialog.tsx` | 통관고유부호 → 화주명 → 첫 선적서류(선택) → 맨 아래 [등록] → 같은 창 진행 단계(…→ AI가 설정 추천 중) → [화주 설정으로 →] | [개선] |
| `components/settings/FirstQuestions.tsx` | 질문 카드(꼭 필요한데 모르는 것만) | [신규] |
| `components/settings/RuleGroups.tsx` | 규칙 칸 상태 3가지(파랑 사람·초록 AI·회색 기본) + 'AI 추천' 표시·근거 | [개선] |
| `app/settings/rules/page.tsx` | 맨 위 질문 카드 + 색 안내 줄 | [개선] |
| `lib/api/settings.ts`, `lib/text/settings.ts` | API·문구 | [개선] |

## 9. 테스트

1. `facts`: 색상·부분품·세트 줄, 서류 종류 세기
2. AI 추천 중 catalog에 없는 키·잘못된 값 → 버림
3. 색상 칸 없는데 `group_by_color=true` 추천 → 버림, 질문 카드로
4. 확신 low → 초록 아님, 질문 카드
5. `folder_search_basis`·`photo_submission_mode`는 추천이 있어도 근거 없으면 카드
6. AI 꺼짐 → 코드 사실로 `required_docs`·색상만 초록, 나머지 카드
7. 화주명을 가리지 못하면 AI를 부르지 않음
8. 저장하면 초록이 사라지고 설정 파일에 값
9. B/L 2개 올림 → first-docs 거절

## 10. 순서·시간

| 단계 | 내용 | 시간 |
|---|---|---|
| 1 | 꼭 필요한 규칙 목록 확정(5장) | 지금 |
| 2 | 화주 추가 창 + first-docs(저장·판독) | 반나절 |
| 3 | onboarding: facts·suggest(AI)·check + 프롬프트 + 테스트 | 하루 |
| 4 | 화주 설정: 초록 표시 + 질문 카드 | 반나절 |
| 5 | 가상 C사 선적서류(`samples/C`)로 처음부터 끝까지 | 반나절 |

## 11. 열린 질문

- [ ] 5장 '꼭 필요한 규칙' 목록에서 빼거나 더할 것
- [ ] 초록 칸을 그대로 저장하면 '확인함'으로 볼지(지금 설계), 초록 칸을 하나씩 눌러 확인하게 할지
- [ ] 첫 서류를 바로 검역 리스트 첫 선적 건으로 넣을지(지금 설계: 넣음)
- [ ] 새 화주 서류를 AI로 보내는 범위(화주명 가린 뒤 판독 결과 요약만 — 원본 이미지는 안 보냄)
- [ ] JUJ 파일(NewShipperDialog·RuleGroups·a4_settings)을 KHS가 고친 뒤 넘길 범위
