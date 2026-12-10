// 공통 화면 문구 (DESIGN 8장). 영역 문구는 lib/text/<영역>.ts. 담당: KHS
export const T = {
  appName: "기구·용기·포장 검역 신고 관리",
  // 용어 열린 질문(확인 필요 1): "검역" vs "수입신고 검사". 정해질 때까지 이 상수 하나로 쓴다
  inspectionWord: "검역",
  // 위 탭 2개(12/06 팀 회의 탭 간소화). 기업 설정은 사이드바 화주 목록, 연결 설정은 사용자 이름 위 창
  tabs: {
    alerts: "만료 알림",
    judge: "검역 신고 리스트",
  },
  // 탭별 사이드바 메뉴 (DESIGN 2장 사이드바 표). 경로는 lib/nav.ts
  side: {
    home: { overview: "전체 현황" },
    // 만료 알림 탭 사이드바(HS 요청 12/07): 만료 알림 · 실적 관리(엑셀처럼)
    alerts: { home: "만료 알림", records: "실적 관리" },
    registry: { records: "실적 현황", factories: "해외제조업소 코드", alerts: "만료 알림" },
    // 검역 리스트 탭 사이드바 = 업무 순서 3단계 (검역 리스트 탭 0단계, HS 요청 11/26)
    list: { upload: "서류 올리기·추출", review: "서류 대조·검수", table: "완성된 검역 리스트" },
    judge: { all: "전체 등록 사항", groups: "판단·수정", evidence: "판단 근거", items: "품목사항" },
    itemSheet: { all: "검역이력" },
    settings: { shippers: "화주 선택·관리", rules: "규칙 설정", versions: "규칙 버전 보기" },
    connections: { all: "전체 연결", ai: "AI 모델" },
  },
  // 작업 화주 (탭 1 기업 설정 첫 화면에서 고름, 모든 탭 공용. HS 요청 11/25)
  shipperPick: {
    current: "작업 화주",
    none: "아직 안 고름",
    change: "화주 바꾸기",
    goPick: "사이드바에서 화주 고르기",
    needFirst: "왼쪽 사이드바 화주 목록에서 화주를 먼저 고르세요. 고른 화주의 자료만 이 화면에 보입니다.",
  },
  // 사이드바 접기 버튼 (☰). 상태는 브라우저 localStorage "dl_sidebar_open"
  sidebar: { open: "사이드바 열기", close: "사이드바 닫기", versions: "규칙 버전 보기" },
  // 오른쪽 위 연결 배지와 이름 사이 버튼(HS 12/10: 사이드바 아래 작은 링크에서 옮김)
  ruleTimeline: { label: "규칙 타임라인", hint: "규칙 버전 보기: 지금 규칙·결과물과 지난 규칙 기간 기록" },
  // 사용자 이름에 마우스를 올리면 뜨는 연결 상태 창(예전 탭 5, 12/06)
  conn: {
    title: (ok: number, total: number) => `연결 상태 · ${ok}/${total} 연결됨`,
    badge: (ok: number, total: number) => `연결 ${ok}/${total}`,
    ok: "연결됨",
    off: "끊김",
    never: "검사 전",
    check: "연결 검사",
    checking: "검사 중…",
    open: "연결 설정 열기 →",
    last: (when: string) => `마지막 검사 ${when} · AI 모델 고르기도 연결 설정에서`,
  },
  login: {
    username: "아이디",
    password: "비밀번호",
    submit: "로그인",
    submitting: "로그인 중…",
    help: "아이디·비밀번호를 모르면 관리자에게 문의하세요.",
  },
  logout: "로그아웃",
  loading: "불러오는 중…",
  saving: "저장 중…",
  retry: "다시 시도",
  cancel: "취소",
  close: "닫기",
  save: "저장",
  noData: "자료 없음",
  shipper: "화주",
  pickShipper: "화주를 고르세요",
  networkError: "서버에 연결할 수 없습니다. 백엔드가 켜져 있는지 확인하세요.",
  unknownError: "알 수 없는 오류가 났습니다. 다시 시도해 주세요.",
  integrations: {
    llmOff: "AI 판독 꺼짐: 엑셀·글자 PDF만 자동 판독",
    unipassMock: "유니패스 가상 자료(mock) 모드",
    driveOff: "드라이브 연동 꺼짐: 서류는 이 PC에만 저장",
  },
} as const;
