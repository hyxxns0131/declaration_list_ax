"use client";
// 색상 칸(12/07 LSY): 값 + [근거]. 누르면 칸 아래에 근거(어느 실적 성적서 검체 색인지)·메모가 열린다.
// 색상은 후보 고르기가 없어 JudgeEvidence 창 대신 칸 안에서 펼친다. 담당: LSY
import { useState } from "react";
import { colors, font, space } from "@/components/ui/tokens";
import { JUDGE } from "@/lib/text/judge";
import type { HistoryRow } from "@/lib/types/history";

export function ColorCell({
  row,
  column,
  value,
}: {
  row: HistoryRow;
  column: string;
  value: string;
}) {
  const [open, setOpen] = useState(false);
  const cell = row.cells[column];
  const evidence = cell?.evidence ?? [];
  if (!value) return <span>-</span>;
  if (evidence.length === 0 && !cell?.memo) return <span>{value}</span>;
  return (
    <span
      style={{
        display: "inline-flex",
        flexDirection: "column",
        gap: space.xs,
        minWidth: 0,
      }}
    >
      <span
        style={{
          display: "inline-flex",
          gap: space.xs,
          alignItems: "baseline",
          flexWrap: "wrap",
        }}
      >
        <span>{value}</span>
        <button
          type="button"
          aria-expanded={open}
          onClick={() => setOpen((v) => !v)}
          style={{
            border: `1px solid ${colors.border}`,
            borderRadius: 6,
            background: "none",
            cursor: "pointer",
            color: colors.primary,
            padding: "0 6px",
            fontSize: font.sm,
          }}
        >
          {JUDGE.page.editCell}
        </button>
      </span>
      {open && (
        <span
          style={{ fontSize: font.sm, color: colors.text, fontWeight: 400 }}
        >
          {evidence.map((e, i) => (
            <span key={`${e.ref}-${i}`} style={{ display: "block" }}>
              <strong>{JUDGE.sources[e.source] ?? e.source}</strong> {e.note}
            </span>
          ))}
          {cell?.memo && cell.memo !== evidence[0]?.note && (
            <span style={{ display: "block", color: colors.needCheck }}>
              {cell.memo}
            </span>
          )}
        </span>
      )}
    </span>
  );
}
