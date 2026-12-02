// 서류 검수 패널 문구 (DESIGN 4장). 담당: KHS
// ③ 빨간 칸(서류끼리 다름) 고르기 창(HS 요청 12/01)
export const PICKER = {
  title: (col: string) => `${col}: 서류끼리 다름`,
  sub: "맞는 값을 누르면 바로 저장돼요(✎ 사람이 고름). 나머지 칸은 그대로예요.",
  src: { CI: "인보이스", PL: "패킹리스트", BL: "B/L", UNIPASS: "유니패스" } as Record<string, string>,
  use: "이 값으로",
  loading: "서류별 값을 불러오는 중…",
  none: "이 칸은 지금 서류끼리 다르지 않아요(새로고침해 보세요).",
  detail: "자세히 보기(서류별 전체 값)",
  close: "닫기",
} as const;

// 검수 패널 맨 위 "필요한 것"(HS 요청 12/01)
export const NEED = {
  title: "필요한 것",
  driveHint: (path: string, files: string[]) => `(드라이브 서류 접수(공유본) > ${path} 에 ${files.join(", ")} 있음 → 2번 탭에 등록)`,
} as const;

// ② 1차 확인 화면(HS 요청 12/01)
export const PANEL = {
  item: "항목",
  state: "상태",
  cols: { CI: "인보이스", PL: "패킹리스트", BL: "B/L", CO: "원산지증명서", UNIPASS: "유니패스", LIST: "완성된 리스트" },
  final: "최종 값 · 근거",
  useThis: "이 값으로",
  manual: "직접 입력",
  save: "저장",
  chosen: (v: string) => `고른 값: ${v || "—"}`,
  intro: "서류에서 읽은 값을 서류별로 나란히 보여 줍니다. 다른 값(■ 다름)만 고르면 되고, 나머지는 확인만 하세요.",
  finish: "1차 확인 완료 → 4번 탭에서 최종 확인",
  finishTip: "이 행을 확인 완료로 표시하고 4번 탭 품목사항(최종 확인 표)으로 갑니다",
  finishBlocked: (n: number) => `서류끼리 다른 값 ${n}개를 먼저 골라 주세요`,
} as const;

export const REVIEW = {
  title: (bl: string, name: string) => `서류 검수 · ${bl} ${name}`,
  mismatch: (n: number) => `불일치 ${n}`,
  edited: (n: number) => `사람 수정 ${n}`,
  openDoc: "원본 서류 보기",
  openDocMenu: "원본 보기",
  shipmentItem: "선적 건 전체 항목 — 한 번 고르면 이 B/L의 모든 품목에 적용됩니다",
  sameItems: (n: number) => `일치하는 항목 ${n}개`,
  stateText: { 일치: "일치", 다름: "다름", "값 없음": "값 없음", 해결됨: "해결됨", 참고: "참고" },
  listDiffLine: "서류끼리는 같고 완성된 리스트 값만 다릅니다 — 쓸 값을 고르세요",
  // 행마다 꼭 누를 필요 없음(SAMC 피드백 11/30). 서류끼리 다른 값을 고르면 그걸로 끝
  confirm: "이 건 확인 완료",
  confirmTip: "선택 사항 — 누르지 않아도 됩니다. 남은 확인 표시(입력 필요 제외)를 지웁니다",
  unconfirm: "확인 취소",
  confirmedNote: "확인 완료: 경고를 해제했습니다(자료 추가 필요는 남습니다)",
  cols: { item: "항목", state: "상태", CI: "인보이스", PL: "패킹리스트", BL: "B/L", UNIPASS: "유니패스", sheet: "완성된 리스트 값" },
  noData: "자료 없음",
  different: "서류끼리 다름",
  editedCell: "담당자가 고친 값",
  warnings: "확인할 칸",
  editedList: "사람이 고친 칸",
  program: "프로그램 값",
  empty: "표에서 행을 고르면 서류 검수 패널이 열립니다.",
  // 검역 리스트 탭 3단계: 값 고르기
  useThis: "이 값으로",
  chosenBtn: "고름",
  manual: "직접 입력",
  memo: "이유 메모(선택)",
  save: "저장",
  saving: "저장 중…",
  saved: (n: number) => `${n}개 항목을 저장했습니다. 완성된 검역 리스트에 '사람이 고름'으로 들어갑니다.`,
  savedOne: (item: string) => `${item}: 고른 값을 바로 저장했습니다(완성된 리스트에 '사람이 고름')`,
  pickHint: "서류끼리 다른 값만 고르면 됩니다. 고르는 즉시 저장돼요(같은 값은 자동으로 들어갔습니다).",
  suggest: "추천",
  aiOff: "AI 분석 꺼짐 (코드 대조만)",
  aiLine: (what: string, doc: string, val: string, conf: number) =>
    `${what}${doc ? ` · 오타로 보이는 서류: ${doc}` : ""}${val ? ` · 추천 값 ${val}` : ""} (확신 ${Math.round(conf * 100)}%)`,
  status: { 일치: "일치", 불일치: "불일치", 해결됨: "해결됨", "비어 있음": "비어 있음", 참고: "참고" },
  refLine: "참고 · 유니패스 값을 씁니다(서류 모선과 다름 — 환적 등)",
  refDiffLine: "참고 · 서류끼리 다르지만 검역이력에 쓰지 않는 값이라 고르지 않아도 돼요(예: 팔레트 무게가 든 총중량)",
  chosenLine: (v: string, note: string, memo: string) =>
    `고른 값: ${v || "—"} · ${note.replace("MANUAL: ", "담당자: ")}${memo ? ` · 메모: ${memo}` : ""}`,
  repick: "다시 고르기",
  refTip: "모선명은 유니패스 기준으로 입력합니다. 서류와 달라도 막지 않고 알려만 드립니다(HS 결정 11/27)",
  emptyValue: "비어 있음",
  emptyTip: "서류에 대조할 값(TOTAL 또는 줄 금액)이 없습니다. 막지 않고 알려 드리기만 합니다",
  listValue: "완성된 리스트 값",
  blocked: "검수 필요",
  pickFirst: "고칠 항목에서 값을 고르거나 직접 입력하세요",
} as const;

/** 항목 이름을 초보자가 알아듣는 말로(백엔드 review.friendly_item과 같은 규칙, HS 요청 11/27) */
export function friendlyItem(name: string, ciTotal?: unknown, lineSum?: unknown): string {
  if (name.startsWith("CI 금액 TOTAL")) {
    if (typeof ciTotal === "number" && typeof lineSum === "number")
      return `인보이스 합계 ${ciTotal.toLocaleString("ko-KR")} / 품목 금액 합 ${lineSum.toLocaleString("ko-KR")}`;
    return "인보이스 합계 ↔ 품목 금액 합";
  }
  return name;
}
