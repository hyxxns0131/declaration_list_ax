"use client";
// 색상 칸(12/07 LSY): 값 + [근거]. 누르면 칸 아래에 근거(어느 실적 성적서 검체 색인지)·메모가 열린다.
// 색상은 후보 고르기가 없어 JudgeEvidence 창 대신 칸 안에서 펼친다. 담당: LSY
import { useState } from "react";
import { Button } from "@/components/ui/Button";
import { cellLevel } from "@/components/judge/cellLevel";
import type { RequiredColumns } from "@/lib/api/judge";
import { patchCell } from "@/lib/api/history";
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
  /** 있으면 노란 칸(확인 필요)에서 [이 값으로 확인] — 재질·재질 구분 근거 창과 같게(12/09 LSY) */
  onChanged?: () => void;
}) {
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const cell = row.cells[column];
  const evidence = cell?.evidence ?? [];
  if (!value) return <span>-</span>;
  const canConfirm =
    !!onChanged &&
    cell?.final_value == null &&
    row.status !== "승인" &&
    cellLevel(row, column, req ?? null) === "yellow";
  const confirm = async () => {
    setBusy(true);
    setErr("");
    try {
      await patchCell(row.row_id, { column, value });
      onChanged?.();
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };
  if (evidence.length === 0 && !cell?.memo && !canConfirm)
    return <span>{value}</span>;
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
          {canConfirm && (
            <span style={{ display: "block", marginTop: space.xs }}>
              <Button
                small
                variant="primary"
                disabled={busy}
                onClick={() => void confirm()}
              >
                {JUDGE.evidence.confirm}
              </Button>
              {err && <span style={{ color: colors.mismatch }}> {err}</span>}
            </span>
          )}
        </span>
      )}
    </span>
  );
}
