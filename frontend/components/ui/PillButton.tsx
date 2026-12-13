"use client";
// 파란 알약 버튼 + 오른쪽 흰 동그라미 아이콘(HS 12/10 참고 그림: 파랑 그라데이션·흰 글씨·부드러운 그림자). 모양은 globals.css .pill-btn
import type { ButtonHTMLAttributes, ReactNode } from "react";

type Icon = "arrow" | "copy" | "download";

const PATHS: Record<Icon, ReactNode> = {
  arrow: (
    <>
      <path d="M5 12h14" />
      <path d="M13 6l6 6-6 6" />
    </>
  ),
  copy: (
    <>
      <rect x="9" y="9" width="11" height="11" rx="2" />
      <path d="M5 15V6a2 2 0 0 1 2-2h9" />
    </>
  ),
  download: (
    <>
      <path d="M12 4v11" />
      <path d="M7 10l5 5 5-5" />
      <path d="M5 20h14" />
    </>
  ),
};

export function PillButton({
  icon = "arrow",
  children,
  className,
  ...rest
}: ButtonHTMLAttributes<HTMLButtonElement> & { icon?: Icon }) {
  return (
    <button type="button" {...rest} className={["pill-btn", className].filter(Boolean).join(" ")}>
      <span className="pill-btn-label">{children}</span>
      <span className="pill-btn-ico" aria-hidden>
        <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={2.4} strokeLinecap="round" strokeLinejoin="round">
          {PATHS[icon]}
        </svg>
      </span>
    </button>
  );
}
