"use client";
// ⋮⋮ 손잡이를 누르면 뜨는 메뉴(12/09 LSY, 노션처럼): 다른 신고건으로 옮기기 · 새 신고건 · 자동 묶음 · 체크. 담당: LSY
import { useEffect, useRef } from "react";
import { colors, font, space } from "@/components/ui/tokens";
import { JUDGE } from "@/lib/text/judge";

const G = JUDGE.grab;

export function GrabMenu({
  x,
  y,
  count,
  groups,
  picked,
  manual,
  onMove,
  onPick,
  onAuto,
  onClose,
}: {
  x: number;
  y: number;
  line: unknown;
  count: number;
  groups: [string, string][]; // [declId, 이름]
  picked: boolean;
  manual: boolean;
  onMove: (target: string) => void;
  onPick: () => void;
  onAuto: () => void;
  onClose: () => void;
}) {
  const ref = useRef<HTMLDivElement | null>(null);
  useEffect(() => {
    const out = (e: globalThis.MouseEvent) => {
      if (ref.current && !ref.current.contains(e.target as Node)) onClose();
    };
    const esc = (e: globalThis.KeyboardEvent) =>
      e.key === "Escape" && onClose();
    window.addEventListener("mousedown", out);
    window.addEventListener("keydown", esc);
    return () => {
      window.removeEventListener("mousedown", out);
      window.removeEventListener("keydown", esc);
    };
  }, [onClose]);
  const item = (label: string, fn: () => void, key?: string) => (
    <button
      key={key ?? label}
      type="button"
      role="menuitem"
      onClick={() => {
        fn();
        onClose();
      }}
      style={{
        display: "block",
        width: "100%",
        textAlign: "left",
        border: "none",
        background: "none",
        padding: "4px 10px",
        cursor: "pointer",
        fontSize: font.sm,
        color: colors.text,
      }}
      onMouseEnter={(e) => (e.currentTarget.style.background = colors.bgSubtle)}
      onMouseLeave={(e) => (e.currentTarget.style.background = "none")}
    >
      {label}
    </button>
  );
  return (
    <div
      ref={ref}
      role="menu"
      style={{
        position: "fixed",
        left: x,
        top: Math.min(y, window.innerHeight - 320),
        zIndex: 50,
        minWidth: 220,
        maxHeight: 300,
        overflowY: "auto",
        background: colors.bg,
        border: `1px solid ${colors.border}`,
        borderRadius: 8,
        boxShadow: "0 6px 20px rgba(0,0,0,0.15)",
        padding: `${space.xs}px 0`,
      }}
    >
      <div
        style={{ padding: "2px 10px", fontSize: font.sm, color: colors.muted }}
      >
        {G.count(count)} · {G.moveTo}
      </div>
      {groups.length ? (
        groups.map(([id, name]) => item(name, () => onMove(id), id))
      ) : (
        <div
          style={{
            padding: "2px 10px",
            fontSize: font.sm,
            color: colors.muted,
          }}
        >
          {G.none}
        </div>
      )}
      <div
        style={{
          borderTop: `1px solid ${colors.border}`,
          margin: `${space.xs}px 0`,
        }}
      />
      {item(G.toNew, () => onMove("new"))}
      {manual && item(G.auto, onAuto)}
      {item(picked ? G.unpick : G.pick, onPick)}
    </div>
  );
}
