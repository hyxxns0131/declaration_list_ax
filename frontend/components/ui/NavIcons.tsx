import type { ReactNode } from "react";

// 사이드바 선 아이콘(HS 12/10 시안): 20px, 선 두께 1.8. 라이브러리 없이 직접 그림(모양: Lucide BellRing·ClipboardList, ISC 라이선스).
// 색은 글자색(currentColor)을 따른다 — 선택 메뉴는 파랑, 다른 메뉴는 globals.css의 .nav-line-icon 규칙이 회청색으로.
function LineIcon({ children }: { children: ReactNode }) {
  return (
    <svg
      className="nav-line-icon"
      width={20}
      height={20}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth={1.8}
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      focusable="false"
      style={{ display: "block", flex: "none" }}
    >
      {children}
    </svg>
  );
}

/** 만료 알림: 울리는 종 */
export function BellRingIcon() {
  return (
    <LineIcon>
      <path d="M10.268 21a2 2 0 0 0 3.464 0" />
      <path d="M22 8c0-2.3-.8-4.3-2-6" />
      <path d="M3.262 15.326A1 1 0 0 0 4 17h16a1 1 0 0 0 .74-1.673C19.41 13.956 18 12.499 18 8A6 6 0 0 0 6 8c0 4.499-1.411 5.956-2.738 7.326" />
      <path d="M4 2C2.8 3.7 2 5.7 2 8" />
    </LineIcon>
  );
}

/** 실적 관리: 클립보드 목록 */
export function ClipboardListIcon() {
  return (
    <LineIcon>
      <rect width="8" height="4" x="8" y="2" rx="1" ry="1" />
      <path d="M16 4h2a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2h2" />
      {/* 시안대로 목록 3줄(점 + 선) */}
      <path d="M11 10h5" />
      <path d="M11 14h5" />
      <path d="M11 18h5" />
      <path d="M8 10h.01" />
      <path d="M8 14h.01" />
      <path d="M8 18h.01" />
    </LineIcon>
  );
}

/** 검역이력: 문서 + 시계(오른쪽 아래) */
export function FileClockIcon() {
  return (
    <LineIcon>
      <path d="M10 22H6a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h8l6 6v2" />
      <path d="M14 2v4a2 2 0 0 0 2 2h4" />
      <circle cx="16.5" cy="17" r="5" />
      <path d="M16.5 14.8V17l1.5 1.2" />
    </LineIcon>
  );
}

/** 품목사항: 문서 + 표 */
export function FileSpreadsheetIcon() {
  return (
    <LineIcon>
      <path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8Z" />
      <path d="M14 2v4a2 2 0 0 0 2 2h4" />
      <rect x="8" y="12" width="8" height="6" rx=".5" />
      <path d="M8 15h8" />
      <path d="M10.7 12v6" />
      <path d="M13.3 12v6" />
    </LineIcon>
  );
}
