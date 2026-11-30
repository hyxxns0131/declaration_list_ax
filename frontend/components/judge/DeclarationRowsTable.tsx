"use client";
// 신고건 1개 안의 행 표(탭 4). 엑셀처럼 칸 고르기·Tab/Enter/방향키 이동·Ctrl+C 복사(피드백 11/30, useSheetGrid).
// 값 수정은 칸의 [근거·수정](또는 F2) → JudgeEvidence. 행 고르기 체크박스와 제품명(상세 패널)은 그대로. 담당: LSY
import { Badge } from "@/components/ui/Badge";
import { colors, font, space } from "@/components/ui/tokens";
import { JUDGE_COLUMNS } from "@/components/judge/JudgeEvidence";
import { useSheetGrid } from "@/components/judge/useSheetGrid";
import { shown } from "@/lib/format";
import { T } from "@/lib/text/common";
import { JUDGE } from "@/lib/text/judge";
import type { HistoryRow } from "@/lib/types/history";

const P = JUDGE.page;
export const MODEL_COLUMN = "한글 제품명(모델넘버)";
// 표 칸(체크박스 칸 제외) — 순서 = 복사 순서
const COLS = [MODEL_COLUMN, JUDGE_COLUMNS.material, JUDGE_COLUMNS.record, JUDGE_COLUMNS.maker];
const EDITABLE = new Set<string>([JUDGE_COLUMNS.material, JUDGE_COLUMNS.record, JUDGE_COLUMNS.maker]);

const th = { textAlign: "left", padding: space.xs, borderBottom: `1px solid ${colors.border}`, fontSize: font.sm } as const;
const td = { padding: space.xs, borderBottom: `1px solid ${colors.border}`, fontSize: font.md, verticalAlign: "top" } as const;

function text(row: HistoryRow, column: string): string {
  if (column === MODEL_COLUMN) return String(shown(row.cells[MODEL_COLUMN]) ?? row.model);
  return String(shown(row.cells[column]) ?? "");
}

export function DeclarationRowsTable({
  rows,
  picked,
  onPick,
  pickLabel,
  activeId,
  onOpen,
  onEdit,
  attention,
}: {
  rows: HistoryRow[];
  picked: Set<string>;
  onPick: (ids: string[], on: boolean) => void;
  pickLabel: string;
  activeId: string | null;
  onOpen: (row: HistoryRow) => void;
  onEdit: (row: HistoryRow, column: string) => void;
  attention: (row: HistoryRow) => string;
}) {
  const values = rows.map((r) => COLS.map((c) => text(r, c)));
  const grid = useSheetGrid(values, ({ r, c }) => {
    if (EDITABLE.has(COLS[c]) && rows[r]) onEdit(rows[r], COLS[c]);
  });
  const ids = rows.map((r) => r.row_id);

  return (
    <div>
      <table
        ref={grid.ref}
        onKeyDown={grid.onKeyDown}
        style={{ width: "100%", borderCollapse: "collapse" }}
        aria-label={P.gridLabel}
      >
        <thead>
          <tr>
            <th style={{ ...th, width: 28 }}>
              <input
                type="checkbox"
                aria-label={pickLabel}
                checked={ids.length > 0 && ids.every((id) => picked.has(id))}
                onChange={(e) => onPick(ids, e.target.checked)}
              />
            </th>
            <th style={th}>{P.rowCols.model}</th>
            <th style={th}>{P.rowCols.material}</th>
            <th style={th}>{P.rowCols.record}</th>
            <th style={th}>{P.rowCols.maker}</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((row, r) => {
            const why = attention(row);
            return (
              <tr
                key={row.row_id}
                style={{
                  color: row.status === "승인" ? colors.approved : colors.text,
                  background: activeId === row.row_id ? colors.primarySoft : why ? colors.mismatchSoft : "transparent",
                }}
              >
                <td style={{ ...td, whiteSpace: "nowrap" }}>
                  <input
                    type="checkbox"
                    aria-label={P.pickRow(text(row, MODEL_COLUMN))}
                    checked={picked.has(row.row_id)}
                    onChange={(e) => onPick([row.row_id], e.target.checked)}
                  />
                  {why && (
                    <span title={why} aria-label={why} style={{ color: colors.mismatch, fontWeight: 700, marginLeft: 4 }}>
                      ⚠
                    </span>
                  )}
                </td>
                {COLS.map((column, c) => {
                  const value = values[r][c];
                  const sel = grid.selected(r, c);
                  return (
                    <td
                      key={column}
                      {...grid.cellProps(r, c)}
                      style={{
                        ...td,
                        outline: "none",
                        boxShadow: sel ? `inset 0 0 0 2px ${colors.primary}` : "none",
                        cursor: "cell",
                      }}
                    >
                      {column === MODEL_COLUMN ? (
                        <>
                          <button
                            type="button"
                            onClick={() => onOpen(row)}
                            title={P.openDetail}
                            style={{
                              border: "none",
                              background: "none",
                              padding: 0,
                              cursor: "pointer",
                              color: colors.primary,
                              fontWeight: 700,
                              textAlign: "left",
                            }}
                          >
                            {value}
                          </button>
                          {row.is_part && <Badge>{P.part}</Badge>}
                        </>
                      ) : (
                        <span style={{ display: "inline-flex", gap: space.xs, alignItems: "baseline", flexWrap: "wrap" }}>
                          <span>{value || <span style={{ color: colors.needCheck }}>{T.noData}</span>}</span>
                          <button
                            type="button"
                            title={JUDGE.evidence.open}
                            onClick={() => onEdit(row, column)}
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
                            {P.editCell}
                          </button>
                        </span>
                      )}
                    </td>
                  );
                })}
              </tr>
            );
          })}
        </tbody>
      </table>
      <div style={{ fontSize: font.sm, color: colors.muted, marginTop: space.xs }}>
        {grid.copied ? P.gridCopied : P.gridHint}
      </div>
    </div>
  );
}
