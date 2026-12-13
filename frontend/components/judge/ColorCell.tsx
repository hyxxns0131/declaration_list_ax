"use client";
// 색상 칸(12/07 LSY): 값 + [근거]. 누르면 칸 아래에 근거(어느 실적 성적서 검체 색인지)·메모가 열린다.
// 12/09 LSY: 칸 안 펼침 대신 근거 창(JudgeEvidence)으로 — 확인·직접 입력·저장·되돌리기까지. 담당: LSY
import { useState } from "react";
import { JudgeEvidence } from "@/components/judge/JudgeEvidence";
import { cellLevel } from "@/components/judge/cellLevel";
import type { RequiredColumns } from "@/lib/api/judge";
import { colors, font, space } from "@/components/ui/tokens";
import { JUDGE } from "@/lib/text/judge";
import type { HistoryRow } from "@/lib/types/history";

export function ColorCell({
  row,
  column,
  value,
  req,
  onChanged,
}: {
  row: HistoryRow;
  column: string;
  value: string;
  req?: RequiredColumns | null;
  /** 있으면 [고치기] 창(근거 + 확인·직접 입력·저장·되돌리기, 12/09 LSY) */
  onChanged?: () => void;
}) {
  const [open, setOpen] = useState(false);
  const level = cellLevel(row, column, req ?? null);
  const editable = !!onChanged && row.status !== "승인";
  if (!value && !editable) return <span>-</span>;
  return (
    <span style={{ display: "inline-flex", gap: space.xs, alignItems: "baseline", flexWrap: "wrap" }}>
      <span>{value || "-"}</span>
      {editable && (
        <button
          type="button"
          onClick={() => setOpen(true)}
          title={level ? JUDGE.page.editCell : undefined}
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
      )}
      {open && onChanged && (
        <JudgeEvidence row={row} column={column} onClose={() => setOpen(false)} onChanged={onChanged} />
      )}
    </span>
  );
}
