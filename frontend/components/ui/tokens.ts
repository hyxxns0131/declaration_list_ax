// 색·간격 토큰. 화면은 이 값만 쓴다 (RULES 5-2, DESIGN 8장). 담당: 공통(KHS 관리)
export const colors = {
  text: "#202d43", // 본문·제목: 진한 남색
  muted: "#68768b", // 흐린 회청색
  border: "#dce3ed",
  bg: "#ffffff",
  bgSubtle: "#f1f4f8",
  primary: "#2875db", // 강조색: 주 버튼·지금 탭·링크
  primarySoft: "#eaf0f8", // 연한 하늘색: 고른 줄·사이드바 지금 메뉴
  // 상태 색: 뜻은 그대로(빨강 불일치·노랑 자료 추가 필요·주황 고친 값·초록 정상), 채도만 조금 낮춤
  mismatch: "#e54560", // 빨강: 서류와 다름
  mismatchSoft: "#fbefee",
  edited: "#b47538", // 주황: 담당자가 고친 값이 서류와 다름
  editedSoft: "#fcf3e9",
  approved: "#9aa5b5", // 회색 글자: 승인 완료
  needInput: "#faf3d9", // 노랑 배경: 자료 추가 필요
  needInputText: "#80580f",
  needCheck: "#78658f", // 보라 글자: 확인 필요(판단 근거 부족)
  needCheckSoft: "#f3f0f7",
  expired: "#9aa5b5", // 취소선 + 회색: 만료 실적
  ok: "#438167",
  okSoft: "#eef6f1",
  overlay: "rgba(30, 42, 68, 0.32)",
  // 화면 틀: 저채도 회청 바탕, 네이비 사이드바, 흰 카드 + 얇은 테두리
  brand: "#2875db", // 강조 글자(링크·지금 메뉴 글자·강조 숫자)
  heading: "#202d43", // 제목: 진한 남색
  pageBg: "#f0f3f8",
  panelBg: "#ffffff",
  panelShadow: "0 8px 32px rgba(30, 42, 68, 0.05)",
  sidebarBg: "#192f50",
  sidebarText: "#c4cede", // 사이드바 다른 메뉴: 흐린 회청색
  sidebarActive: "#2875db", // 사이드바 지금 메뉴: 차분한 파랑
  sidebarActiveText: "#ffffff",
  surface: "#ffffff", // 카드 바탕
  mainBg: "#f0f3f8", // 흰 판 안 내용 칸: 아주 연한 회청(흰 카드가 떠 보이게, 참고 화면 2)
  cardBg: "#f1f4f8", // 카드 안 연한 상자
  cardBorder: "#e4e9f1",
  cardShadow: "0 2px 8px rgba(30, 42, 68, 0.04)",
  rowHover: "#f1f5fa",
  line: "#e4e9f1", // 표 가로줄·머리말 아래 구분선
  thText: "#5d6b80", // 표 머리글
  // 홈(전체 현황) 전용: 위쪽 진한 파랑 띠 (HS 요청 11/28, 포털 대시보드 참고)
  homeBand: "linear-gradient(120deg, #1f5fe0 0%, #2f6fe8 45%, #3b82f6 100%)",
  homeAccent: "#1f5fe0", // 홈 강조 숫자·제목 밑줄
  pillWarnSoft: "#fff1e3",
  pillWarnText: "#a7672f",
} as const;

export const space = { xs: 4, sm: 8, md: 16, lg: 24, xl: 40 } as const;

export const radius = 8;
export const cardRadius = 16;
export const homeCardRadius = 8; // 홈 카드(포털형)는 모서리를 작게
export const panelRadius = 24;
export const sidebarCurve = 0; // 흰 사이드바: 곡선 없음
export const font = { sm: 12, md: 14, lg: 16, xl: 20, xxl: 28 } as const;
