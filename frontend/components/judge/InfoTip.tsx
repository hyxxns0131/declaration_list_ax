"use client";
// ⓘ 사용법: 누르면 조작 방법을 한 번에 보임(12/09 LSY — 표 아래 같은 안내 줄이 반복되던 것 정리). 담당: LSY
import { useState } from "react";

import { colors, font, space } from "@/components/ui/tokens";
import { JUDGE } from "@/lib/text/judge";

// up: 표 맨 아래처럼 아래 공간이 없을 때 위로 연다(12/09 — 아래로 열면 잘림)
export function InfoTip({ lines, up = false }: { lines: readonly string[]; up?: boolean }) {
  const [open, setOpen] = useState(false);
  return (
    <span style={{ position: "relative", display: "inline-block" }}>
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        aria-expanded={open}
        title={JUDGE.info.title}
        style={{
          border: `1px solid ${colors.border}`,
          borderRadius: 999,
          background: open ? colors.primarySoft : colors.bg,
          color: colors.primary,
          fontSize: font.sm,
          padding: "0 8px",
          cursor: "pointer",
        }}
      >
        ⓘ {JUDGE.info.title}
      </button>
      {open && (
        <div
          role="note"
          style={{
            position: "absolute",
            zIndex: 20,
            ...(up ? { bottom: "calc(100% + 4px)" } : { top: "calc(100% + 4px)" }),
            left: 0,
            width: 420,
            maxWidth: "80vw",
            background: colors.bg,
            border: `1px solid ${colors.border}`,
            borderRadius: 8,
            boxShadow: "0 4px 16px rgba(0,0,0,0.12)",
            padding: space.sm,
            fontSize: font.sm,
            color: colors.text,
          }}
        >
          <ul style={{ margin: 0, paddingLeft: 18, display: "grid", gap: 2 }}>
            {lines.map((l) => (
              <li key={l}>{l}</li>
            ))}
          </ul>
        </div>
      )}
    </span>
  );
}
