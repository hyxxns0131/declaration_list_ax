// 서류 올리기 대화상자 문구 (DESIGN 3-1-1). 담당: KHS
export const READER = {
  title: (shipper: string) => `서류 올리기 · ${shipper}`,
  guide: "선적서류 1건(B/L 1건)씩 올려 주세요.",
  drop: "여기로 파일을 끌어 놓거나",
  pick: "파일 고르기",
  kinds: "인보이스·패킹리스트·B/L (PDF, 엑셀, 이미지)",
  recognized: "인식한 서류",
  required: (labels: string) => `(필요 서류: ${labels})`,
  unknownType: "종류 확인 필요",
  submit: "올리기",
  uploading: "올리고 판독하는 중… (대화상자를 닫아도 됩니다)",
  done: (created: number, updated: number) => `판독 완료: 새 행 ${created}개, 고친 행 ${updated}개`,
  reupload: "이미 있는 B/L입니다. 바뀐 칸만 고칩니다.",
  missing: (labels: string) => `빠진 서류: ${labels} → 행에 "자료 추가 필요"로 표시됩니다`,
  readFail: "서류 판독 실패 - 파일 확인 필요",
  noFiles: "파일을 골라 주세요.",
  remove: "빼기",
  // 검역 리스트 탭 1단계 (화면 ①)
  dropTitle: "선적서류를 여기에 끌어다 놓으세요",
  folderRule: "폴더 1개 = 선적서류 1건으로 묶어서 읽습니다",
  pickFolder: "폴더 통째로 고르기",
  waiting: "올리기 전",
  reading: "읽는 중",
  read: "추출 완료",
  failed: "실패",
  summary: (ships: number, missing: number) => `선적 ${ships}건 추출 완료 · 자료 추가 필요 ${missing}`,
  goReview: "대조 결과 보기",
  addToShipment: "이 선적 건에 서류 더 올리기(같은 건으로 묶입니다)",
} as const;

export const DOC_LABELS: Record<string, string> = {
  CI: "인보이스",
  PL: "포장명세서",
  BL: "B/L",
  CO: "원산지증명서",
  INTAKE_LIST: "입고리스트",
  CI_REF: "참고 인보이스",
  IMPORT_DECL: "수입신고서",
  TEST_REPORT: "시험성적서",
  PHOTO: "현품사진",
  LABEL: "한글표시",
  OTHER: "기타 서류",
};

/** 화면 ① 선적 건 카드 문구 (HS 요청 11/27: '?' 대신 말로, 초보자도 쉽게) */
export const CARDS = {
  short: { CI: "CI", PL: "PL", BL: "B/L", CO: "CO", INTAKE_LIST: "입고", PHOTO: "사진", CI_REF: "참고 CI", IMPORT_DECL: "신고서" } as Record<string, string>,
  // 칩: 약어 + 쉬운 이름 + 상태 글자 (색만으로 구분하지 않는다)
  state: {
    ok: "✓ 있음",
    missing: "없음 — 올려 주세요",
    unreadable: "⚠ 값을 못 읽음",
    unknown: "⚠ 어떤 서류인지 모름",
    check: "△ 일부 확인 필요",
  } as Record<string, string>,
  stateHelp: {
    ok: "서류를 읽었습니다.",
    missing: "이 서류가 아직 없습니다. [이 건에 서류 더 올리기]로 올려 주세요.",
    unreadable: "파일은 받았지만 표의 값을 읽지 못했습니다. AI 판독이 꺼져 있거나 양식이 달라서일 수 있어요. 다른 파일로 다시 올리거나 ③ 표에서 값을 직접 넣어 주세요.",
    unknown: "어떤 서류인지 알아보지 못했습니다. 파일 이름에 CI·PL·BL 같은 글자를 넣어 다시 올리면 알아봅니다.",
    check: "읽었지만 못 읽은 칸이 있습니다.",
  } as Record<string, string>,
  noBl: "B/L 번호를 못 찾음",
  noBlHelp: "서류에서 B/L 번호를 읽지 못해 이 건을 묶을 수 없습니다. 번호를 직접 넣어 주세요.",
  blPlaceholder: "B/L 번호 (예: ABCD1234567)",
  saveBl: "B/L 번호 저장",
  savingBl: "저장 중…",
  blSaved: (bl: string) => `B/L ${bl}로 묶었습니다`,
  files: "받은 파일",
  others: "기타 서류",
  rows: (n: number) => `검역 리스트 ${n}행`,
  from: "출처",
  next: {
    enter_bl: "B/L 번호 입력하기",
    upload_missing: "이 건에 서류 더 올리기",
    fix_docs: "이 건에 서류 더 올리기",
    review: "다른 값 고르러 가기",
    read_check: "서류별 읽은 값 보기",
    done: "완성된 리스트 보기",
  } as Record<string, string>,
  nextLine: {
    enter_bl: "할 일: B/L 번호를 넣어 주세요",
    upload_missing: "할 일: 빠진 서류를 올려 주세요",
    fix_docs: "할 일: 못 읽은 서류를 다시 올리거나 값을 직접 넣어 주세요",
    review: "할 일: 서류끼리 다른 값을 골라 주세요",
    read_check: "할 일: 못 읽은 칸이 있어요 — [이 건 다시 읽기]를 누르거나 서류별 읽은 값을 확인해 주세요",
    done: "끝났어요 — 완성된 리스트에 들어갔습니다",
  } as Record<string, string>,
  addMore: "이 건에 서류 더 올리기",
  missingFields: (fields: string[]) => `못 읽은 칸 — ${fields.join(", ")}`,
  // 품목(모델) 표 (HS 요청 11/27 "품목(모델)을 추출해 달라")
  items: "서류별 품목(모델)",
  itemsHelp: "서류마다 적힌 품목이에요. 값이 다르면 ② 완성된 검역 리스트의 빨간 칸을 눌러 골라 주세요.",
  model: "모델",
  part: "부분품",
  metrics: { pcs: "수량(PCS)", cartons: "카톤", net_kg: "순중량(kg)", amount: "금액" } as Record<string, string>,
  notInDoc: "이 서류엔 없음",
  noDoc: "서류 없음",
  differs: "다름",
  noModel: (desc: string) => `모델을 읽지 못함 — 원문 품명: ${desc || "(없음)"}`,
  noItems: "읽은 품목이 없어요. 서류의 표를 읽지 못했을 수 있어요(위 안내 참고).",
  openRow: "② 리스트에서 이 품목 보기",
  headValues: "서류 머리 정보",
  details: "서류별 읽은 값 보기",
  hideDetails: "접기",
  reread: "이 건 다시 읽기",
  rereading: "다시 읽는 중… (AI 판독이면 1~2분)",
  rereadHelp: "올려 둔 파일을 최신 판독 규칙으로 다시 읽습니다(예전에 잘못 읽었을 때)",
  rereadDone: (n: number, bl: string) => `서류 ${n}개를 다시 읽었습니다${bl ? ` · B/L ${bl}` : ""}`,
  del: "이 건 삭제",
  delAsk: (rows: number) =>
    `이 선적 건의 서류${rows ? `와 검역 리스트 ${rows}행` : ""}을 지울까요? 지우기 전에 이 PC에 백업해 둡니다(올린 원본 파일은 그대로).`,
  delYes: "네, 지울게요",
  delNo: "아니요",
  delDone: (docs: number, rows: number) => `서류 ${docs}개${rows ? `·행 ${rows}개` : ""}를 지웠습니다(백업해 둠)`,
  locked: "승인된 행이 있어 지울 수 없습니다",
  todo: (n: number, first: string) => (n ? `지금 할 일 ${n}건 — 맨 위 "${first}"부터 해 주세요` : "지금 할 일이 없어요. 새 서류가 오면 [서류 올리기]를 눌러 주세요"),
  groupTodo: (n: number) => `할 일 있는 건 ${n}`,
  groupDone: (n: number) => `끝난 건 ${n}`,
} as const;

// 검역 리스트 ① 서류 가져오기 3가지 (HS 요청 11/28)
export const SOURCES = {
  title: "서류 가져오기",
  sub: "폴더 1개 = 선적서류 1건. 같은 파일은 두 번 가져오지 않고, 담당자가 고른 값은 그대로 둡니다.",
  tabs: { pc: "내 PC에서 올리기", db: "DB에서 고르기", drive: "구글 드라이브에서 고르기" },
  pcHint: "인보이스·패킹리스트·B/L 파일이나 폴더를 직접 올립니다.",
  pcButton: "파일·폴더 올리기",
  dbHint: "팀 DB(Supabase)에 올려 둔 선적서류 폴더에서 고릅니다. 읽기만 합니다.",
  driveHint: (roots: string) => `구글 드라이브(${roots || "폴더 미설정"})에서 서류가 든 폴더를 고릅니다. 읽기만 합니다.`,
  loading: "목록을 읽는 중…",
  reload: "목록 다시 읽기",
  showAll: "모든 화주 폴더 보기",
  showAllDrive: "모든 폴더 보기",
  empty: "가져올 폴더가 없습니다.",
  files: (n: number) => `파일 ${n}개`,
  imported: "가져옴",
  partly: (n: number, all: number) => `${n}/${all} 가져옴`,
  pickAll: "가져오지 않은 것 모두 고르기",
  clear: "고른 것 지우기",
  picked: (n: number) => `${n}건 고름`,
  run: (n: number) => `고른 ${n}건 가져오기`,
  running: "가져와서 읽는 중… (건마다 몇 초 걸립니다)",
  status: { imported: "새로 가져옴", added: "새 파일만 더함", skipped: "이미 가져옴(건너뜀)", failed: "실패" },
  result: (bl: string, rows: number) => `${bl ? `B/L ${bl}` : "B/L 확인 필요"} · 행 ${rows}개`,
  done: (n: number, skipped: number, failed: number) =>
    `${n}건 가져왔습니다${skipped ? ` · 이미 있던 ${skipped}건 건너뜀` : ""}${failed ? ` · 실패 ${failed}건` : ""}`,
  max: "한 번에 20건까지 가져올 수 있습니다.",
  off: "연결 안 됨",
  switched: (n: number) => `이미 있던 서류 ${n}개의 출처를 '구글 드라이브'로 바꿨습니다(값은 그대로)`,
  // 구글 드라이브 연결 상태 줄 (HS 요청 11/30)
  driveLabel: "구글 드라이브",
  driveOk: "연결됨",
  driveOff: "연결 안 됨",
  driveCheck: "연결 검사",
  driveChecking: "검사 중…",
} as const;

// 서류 출처 배지(글자, HS 요청 11/30): 구글 드라이브 · 직접 올림 · DB
export const SOURCE_LABELS: Record<string, string> = {
  drive: "구글 드라이브",
  upload: "직접 올림",
  db: "DB",
  unknown: "출처 기록 없음",
};
export const SOURCE_TIP = "이 서류를 어디서 가져왔는지 (같은 파일이 드라이브에도 있으면 '구글 드라이브')";
export const VIEW_RESTRICTED = "원본 보기 제한 — 화주 정보 보호";

/** 배포 서버가 드라이브 서류를 다시 읽을 때(HS 요청 12/13) */
export const DRIVE_RELOAD = {
  reading: (done: number, total: number) =>
    total ? `드라이브 서류 읽는 중 ${done}/${total}` : "드라이브 서류 읽는 중",
  note: "배포 서버는 켜질 때 드라이브 서류(현품 사진 및 라벨·처리완료·선적서류)를 다시 읽습니다. 몇 분 걸려요.",
  failed: "드라이브 서류를 다 읽지 못했습니다",
  retry: "다시 시도",
};
