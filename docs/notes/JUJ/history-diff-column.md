# 표의 구분 칸 (`history_diff_column`) — LSY 요청, JUJ 12/07

| 항목 | 내용 |
|---|---|
| 칸 이름 | 표의 구분 칸 (`history_diff_column`, 제안) — 기업 설정 › 행 구성 |
| 설명 | 검역이력·판단 수정 표 맨 앞에 보여줄 항목입니다. |
| 값 | 검역이력 열 이름 그대로(`core/schema/history.py`): `"한글 제품명(모델넘버)"`(C_NAME_KO) · `"영문 제품명"`(C_NAME_EN) · `"실적접수번호 (승인일)"`(C_RECORD) · `null`(기본값 사용) |
| 기본값 | `null` (default.json). A사·B사도 비움 — 지금 표시 방식 그대로 |

- 고른 칸의 **값을 그대로** 보여 준다. 모델명만 따로 뽑은 새 값이 아니다(화면 선택지도 '모델 정보: 한글 제품명(모델넘버)').
- 저장·허용값 검사는 a4_settings(catalog `options`), 잘못된 값은 400 `invalid_input`.
- 저장 확인 팝업: 변경 항목 '표의 구분 칸', 이전·변경 후는 선택지 이름(비움 = '기본값 사용').

## 공개 함수
`a4_settings/engine/service.history_diff_column(shipper_id) -> str | None`
- 고른 열 이름 또는 `None`. 모르는 값(손상된 저장 값)도 `None`.
- **`None`일 때 기존 방식은 LSY가 표 쪽에서 적용한다**(이 함수는 대신 계산하지 않음):
  `folder_search_basis(shipper_id)`가 `"model"`이면 한글 제품명(모델넘버), `"record"`면 영문 제품명.

## LSY 연결 요청 (JUJ는 고치지 않음)
- `FinalEditTable`·`groupDiff.ts`: 맨 앞 구분 칸을 `history_diff_column` 값으로 고르고, `None`이면 위 기존 방식.
- 연결 뒤 JUJ: `frontend/lib/text/settings.ts`의 `notLinked.history_diff_column`('표 반영은 연결 전') 줄을 지우고 `effects`에 한 줄 추가.

테스트: `a4_settings/shippers/tests/test_history_diff_column.py`
