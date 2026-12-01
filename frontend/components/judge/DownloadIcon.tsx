import type { ReactNode } from "react";

// 내려받기 아이콘(화살표 + 받침). 그림 파일·라이브러리 없이 직접 그림, 색은 글자색(currentColor)을 따른다 — 파란 버튼 위에서는 흰색. 담당: LSY (12/01)
export function DownloadIcon({ size = 16 }: { size?: number }) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth={2.4}
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      focusable="false"
      style={{ display: "inline-block", verticalAlign: "-3px", flex: "none" }}
    >
      <path d="M12 3v12" />
      <path d="M7 10l5 5 5-5" />
      <path d="M4 15v4a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-4" />
    </svg>
  );
}

/** 아이콘 + 글자(버튼 안) */
export function WithDownload({ children }: { children?: ReactNode }) {
  return (
    <span style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
      <DownloadIcon />
      {children}
    </span>
  );
}
