# 신고 묶음 조건 해제 — JUJ, 2026-12-07 (HS 요청)

이전 지시 "공통 필수 규칙(동일 모선·동일 제조업소) 잠금 유지"를 대체한다. 신고 묶음 체크박스는 모두 끌 수 있다.

## 설정(JUJ, 반영함)
| 키 | 화면 | 기본 |
|---|---|---|
| `group_by_vessel` (새 키) | 모선이 같아야 같은 신고 | 켬 |
| `group_by_maker` | 제조사가 같아야 같은 신고 (잠금 해제) | 켬 |
| `group_by_material` | 재질이 같아야 같은 신고 | 켬 |
| `group_by_color` | 색상이 같아야 같은 신고 | 끔(B사 켬) |

- 백엔드 강제 제거: `engine.merge_rules`의 `group_by_maker=True`, `NOT_OVERRIDABLE`의 `group_by_maker`, `shippers.validate`의 거절·강제, `save_shipper_tracked`·`dry_run`의 키 제거.
- 화면: 표시 전용 '동일 모선 필수' 줄 삭제, 저장할 때 `group_by_maker`를 빼던 코드(`ShipperManager.editable`) 삭제.
- 네 조건을 끌 때 확인 팝업 "정말 해제하시겠습니까?"([취소] [해제]). 취소·X·Esc = 체크 유지, [해제] = 편집 상태만. 저장은 기존 [저장] → 저장 확인 팝업.
- 해제 저장은 규칙 변경이라 규칙 버전·규칙 기간이 기존 방식대로 기록된다. 기존 행·과거 버전은 다시 계산하지 않는다.

## LSY 변경 요청 (a3_judge/grouping) — 패치: 바탕화면 `SAMC_묶음해제/grouping_switches_lsy.patch`
1. `grouping/keys.py` `row_key`: `vessel_key`는 `group_by_vessel`(기본 True)일 때만, `factory_code`는 `group_by_maker`(기본 True)일 때만. 끄면 빈 값.
2. `grouping/split.py` `group_rows`: '화물관리번호 없음'·'제조사 없음' 경고는 그 조건이 켜졌을 때만.
3. `grouping/tests/test_switches.py`: `test_group_by_maker_is_locked_on`(잠금 확인)을 켬/끔 결과 테스트 4개로 바꿈.
- `item_sheet/validate.py`(한 신고건 검사)는 `row_key`를 그대로 쓰므로 함께 맞춰진다.
- 적용 전에는 모선·제조사를 꺼도 묶음이 그대로 나뉜다(화면에 '연결 전' 표시). 재질·색상은 지금도 반영된다.
- 확인: 패치 적용 사본에서 전체 922개 통과(남은 1개는 사본에 실제 화주명 목록이 없어 생긴 a0_reader 환경 차이).

## KHS 확인 요청
- `core/schema/shipper.py` 22행 주석 "공통, 끌 수 없음 — RULES 11-6" 고치기, 필요하면 `group_by_vessel: bool = True` 선언(지금은 extra로 동작).
- RULES.md 11-6 "반드시 조건(같은 모선·같은 제조업소)" 문구를 이번 결정에 맞게.
- 품목사항 묶음 ZIP 파일 이름(`item_sheet/bulk.py`)은 모선을 끄면 모선 칸이 비어 이름에 빠진다(LSY).
