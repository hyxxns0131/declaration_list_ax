# 자료 폴더 검색 기준 — 설정 추가와 연결 요청 (JUJ, 2026-12-05)

## 1. 설정
| 항목 | 값 |
|---|---|
| 칸 이름 | 자료 폴더 검색 기준 (`folder_search_basis`, 제안) |
| 화면 위치 | 기업 설정 › 규칙 설정 › 접수: 드라이브 접수 폴더 → 실적 구분 기준 → **자료 폴더 검색 기준** → 받는 서류 |
| 선택지 | `model` = 모델번호, `record` = 실적번호 |
| A사 | 모델번호 (`rules/shippers/A.json`) |
| B사 | 실적번호 (`rules/shippers/B.json`) |
| 공통 기본값·새 화주 | 없음(`null`). 화면에 "설정 필요"로 표시, 고른 뒤 저장 |

- 근거: A사는 '현품사진 및 한글표시 사항/{모델}' 폴더를 쓰고, B사는 실적접수번호 이름의 폴더를 쓴다. 이 내용은 LSY `a3_judge/model_docs`의 12/02 기록을 따랐다.
- 새 화주는 근거가 없어 기본값을 정하지 않는다.
- **실적 구분 기준과 다른 설정이다.**
  - 자료 폴더 검색 기준: 근거 자료(현품사진·라벨·이전 수입신고서)가 든 폴더를 **찾는 방법**
  - 실적 구분 기준(`same_record_same_spec`·`color_check` 묶음): 사용할 수 있는 실적을 **비교하는 조건**
- 이 설정은 새 모델·새 폴더를 '신규 실적 필요'로 판단하는 데 쓰지 않는다. 그런 로직은 넣지 않았다.

## 2. 구현 (JUJ 담당 폴더만)
- `backend/rules/catalog.json`: 접수 묶음 맨 앞에 select 규칙을 추가했다.
  - `allow_unset: true`: 아직 고르지 않은 값(`null`)을 허용한다.
  - `unset_label: "설정 필요"`
- `backend/rules/default.json`: `null` / `A.json`: `model` / `B.json`: `record`
- `a4_settings/shippers/service.validate` 검증
  - 고르기 칸 값은 글자 또는 비움만 받는다(숫자·목록·객체 거절).
  - `allow_unset` 칸만 비움(`null`)을 허용한다. 다른 고르기 칸은 지금처럼 비울 수 없다.
- 공개 값: `a4_settings/engine/service.folder_search_basis(shipper_id) -> "model" | "record" | None`
  - `None`은 설정 필요 또는 모르는 값이다.
  - 다른 담당은 이 함수만 import한다(AGENTS 4-2).
  - 값 이름은 `model_docs`의 `basis`('model'·'record')와 같게 맞췄다.
- 화면(`RuleGroups.tsx`, `lib/text/settings.ts`)
  - 비어 있으면 드롭다운에 "설정 필요"와 노란 배지, "아직 고르지 않았습니다" 안내를 보인다.
  - 기본값이 없는 칸이라 고른 값을 '공통과 다름'으로 보이지 않는다.
  - **"연결 전:"** 한 줄을 둔다. 저장만 되고 아직 검색에 쓰이지 않는다는 뜻이다. "무엇이 바뀌나"(적용 효과)에는 넣지 않았다.
- `core/schema/shipper.py`는 바꾸지 않았다(`extra="allow"`라 새 키가 그대로 들어감).

> **12/07 연결:** 사용자 승인으로 JUJ가 LSY `model_docs.find_model_docs`(`search_order`)와 KHS `rows._model_docs_hint`(실적번호 전달)를 고쳤다.
> 'model'·비움 = 모델번호 폴더 → 실적번호 폴더, 'record' = 실적번호 폴더 → 모델번호 폴더. 먼저 찾은 폴더 하나만 쓰고 그 화주 폴더 밖은 보지 않는다.
> 화면의 '연결 전' 줄을 지우고 '무엇이 바뀌나' 한 줄을 넣었다. 테스트: `model_docs/tests/test_search_basis.py`, `a1_history/rows/tests/test_model_docs_hint.py`. 아래는 요청 당시 기록.

## 3. 연결 요청 (연결 전에는 화면에 '연결 전' 표시 유지)
지금 검색 순서는 화주와 관계없이 **모델번호 폴더 → 없으면 실적번호 폴더**다(`a3_judge/model_docs/service.find_model_docs`).

1. **LSY — `a3_judge/model_docs/service.find_model_docs`**
   - `engine.folder_search_basis(shipper_id)`를 읽어 순서를 정해 주세요.
     - `"model"`: 모델 폴더를 먼저 찾기(지금과 같음)
     - `"record"`: 실적번호 폴더를 먼저 찾기
     - `None`: 지금 순서 그대로, 결과에 '자료 폴더 검색 기준 설정 필요' 메모
   - 정한 쪽에서 못 찾았을 때 다른 쪽도 찾을지(지금처럼 대체 검색)는 LSY·PM이 정해 주세요. 이 설정은 '신규 실적 필요' 판단에 쓰지 않습니다.
   - `label_read`도 `find_model_docs`를 거치므로 따로 고칠 것은 없습니다.
2. **KHS — `a1_history/rows/service._model_docs_hint`**
   - 지금은 `find_model_docs(shipper_id, model)`만 불러 실적번호를 넘기지 않습니다.
   - 실적번호 폴더를 쓰는 화주(B사)에도 힌트가 나오게 하려면 행의 실적접수번호도 넘겨야 합니다(1번 반영 후).
3. **KHS — `a2_registry/drive_import`**
   - 모델 폴더 이름과 '정밀 실적 …' 폴더를 읽습니다. 화주별 기준을 따라야 하는지 확인 부탁드립니다.
4. **KHS(문서) — RULES.md 11-11 표, DESIGN.md 7장 그림**
   - 아래 한 줄과 화면 위치 반영을 요청합니다(루트 문서는 KHS 담당이라 고치지 않음).
   - `| 접수 | folder_search_basis (제안) | 자료 폴더 검색 기준(모델번호/실적번호) | 없음(설정 필요) | 모델번호 | 실적번호 |`

연결이 끝나면 JUJ가 화면의 '연결 전' 줄을 지우고 "무엇이 바뀌나" 한 줄로 바꾼다.

## 4. 확인
- 테스트: `a4_settings/shippers/tests/test_folder_search_basis.py`
  - 정의·실적 구분 기준과 분리
  - A·B·새 화주 값
  - 저장·재조회, 기준과 같으면 저장 값에서 빠짐
  - 비움 허용
  - 잘못된 값 거절(저장 안 됨)
  - 손상된 값은 None
  - 다른 고르기 칸은 비움 거절
  - API
- 실제 원본 자료·드라이브·Supabase에는 접속하지 않았다.
