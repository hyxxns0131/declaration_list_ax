"use client";
// 신고건 1개 안의 행 표(탭 4). 엑셀처럼 칸 고르기·Tab/Enter/방향키 이동·Ctrl+C 복사(피드백 11/30, useSheetGrid).
// 칸의 [근거·수정](또는 F2) → JudgeEvidence(후보 고르기만). 제품명 → 상세 패널. 행 고르기 체크박스는 버튼 줄이기로 뺌(12/01). 담당: LSY
import { Badge } from "@/components/ui/Badge";
import { colors, font, space } from "@/components/ui/tokens";
import { JUDGE_COLUMNS } from "@/components/judge/JudgeEvidence";
import { useSheetGrid } from "@/components/judge/useSheetGrid";
import { GROUP_COL, groupLabels, primaryColumn } from "@/components/judge/groupDiff";
import { shown } from "@/lib/format";
import { T } from "@/lib/text/common";
import { JUDGE } from "@/lib/text/judge";
import type { HistoryRow } from "@/lib/types/history";

const P = JUDGE.page;
export const MODEL_COLUMN = "한글 제품명(모델넘버)";
// 표 칸(체크박스 칸 제외) — 순서 = 복사 순서
// 위 신고건 요약표(제조업소 · 재질 · 실적)와 같은 흐름으로(12/01 A안)
export const COLOR_COLUMN = "색상";
// 색상 칸은 늘 보임(12/01, B사 시트 모양). 값만 보여 주고 [근거]는 없음
const BASIC = [MODEL_COLUMN, JUDGE_COLUMNS.maker, JUDGE_COLUMNS.material, COLOR_COLUMN, JUDGE_COLUMNS.record];
const EDITABLE = new Set<string>([JUDGE_COLUMNS.material, JUDGE_COLUMNS.record, JUDGE_COLUMNS.maker]);

const th = { textAlign: "left", padding: space.xs, borderBottom: `1px solid ${colors.border}`, fontSize: font.sm } as const;
const td = { padding: space.xs, borderBottom: `1px solid ${colors.border}`, fontSize: font.md, verticalAlign: "top" } as const;

function text(row: HistoryRow, column: string, labels: Map<string, string>): string {
  if (column === GROUP_COL) return labels.get(row.row_id) ?? "";
  if (column === MODEL_COLUMN) return String(shown(row.cells[MODEL_COLUMN]) ?? row.model);
  return String(shown(row.cells[column]) ?? "");
}

export function DeclarationRowsTable({
  rows,
  activeId,
  onOpen,
  onEdit,
  attention,
  decl,
  columns,
}: {
  rows: HistoryRow[];
  activeId: string | null;
  /** 없으면 제품명은 글자만(12/03: 아래 상세 패널 없앰 — 근거는 칸의 [근거] 창에서) */
  onOpen?: (row: HistoryRow) => void;
  onEdit: (row: HistoryRow, column: string) => void;
  attention: (row: HistoryRow) => string;
  /** 이 행들이 속한 신고건의 묶음 값. 같은 값은 흐리게, 다를 때만 진하게(12/01 B안) */
  decl?: { factoryCode: string; material: string; recordNos: string[] };
  /** 보여 줄 칸(검역이력 시트 순서, 12/03 회의). 없으면 예전 5칸 */
  columns?: string[];
}) {
  const base = columns?.length ? columns : BASIC;
  // 맨 앞: 구분(같은 신고건 안 차이) → 기준 칸(A사 모델명 / B사 실적번호, 12/04)
  const key = primaryColumn(rows, MODEL_COLUMN);
  const labels = groupLabels(rows);
  const COLS = [...(labels.size ? [GROUP_COL] : []), key, ...base.filter((c) => c !== key)];
  const sameAsDecl = (column: string, value: string): boolean => {
    if (!decl || !value) return false;
    if (column === JUDGE_COLUMNS.material) return !!decl.material && value.trim() === decl.material.trim();
    if (column === JUDGE_COLUMNS.record) return decl.recordNos.some((n) => n && value.startsWith(n));
    if (column === JUDGE_COLUMNS.maker) return !!decl.factoryCode && value.includes(decl.factoryCode);
    return false;
  };
  const values = rows.map((r) => COLS.map((c) => text(r, c, labels)));
  const grid = useSheetGrid(values, ({ r, c }) => {
    if (EDITABLE.has(COLS[c]) && rows[r]) onEdit(rows[r], COLS[c]);
  });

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
            <th style={{ ...th, width: 28 }} />
            {COLS.map((c) => (
              <th key={c} style={{ ...th, whiteSpace: "nowrap" }} title={c}>
                {c.split(" (")[0]}
              </th>
            ))}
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
                  // 문제 행은 늘 같은 빨강 배경, 상세를 연 행은 왼쪽 파란 줄만(12/01: 선택 파랑이 문제 빨강을 덮어 색이 섞여 보임)
                  background: why ? colors.mismatchSoft : "transparent",
                  // 상세를 연 제품: 굵은 왼쪽 줄 + 파란 테두리 + '보는 중'(12/01: 무엇을 눌렀는지 더 잘 보이게)
                  boxShadow: activeId === row.row_id ? `inset 6px 0 0 ${colors.primary}, inset 0 0 0 2px ${colors.primary}` : undefined,
                }}
              >
                <td style={{ ...td, whiteSpace: "nowrap" }}>
                  {why && (
                    <span title={why} aria-label={why} style={{ color: colors.mismatch, fontWeight: 700, marginLeft: 4 }}>
                      ⚠
                    </span>
                  )}
                </td>
                {COLS.map((column, c) => {
                  const value = values[r][c];
                  return (
                    <td
                      key={column}
                      {...grid.cellProps(r, c)}
                      style={{
                        ...td,
                        outline: "none",
                        boxShadow: "none", // 탭 4는 선택 테두리 없음(12/01)
                        cursor: "cell",
                      }}
                    >
                      {column === MODEL_COLUMN && !onOpen ? (
                        <>
                          <span style={{ fontWeight: 700, whiteSpace: "nowrap" }}>{value}</span>
                          {row.is_part && <Badge>{P.part}</Badge>}
                        </>
                      ) : column === MODEL_COLUMN && onOpen ? (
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
                          {activeId === row.row_id && (
                            <Badge tone="info">
                              {P.viewing}
                            </Badge>
                          )}
                        </>
                      ) : column === COLOR_COLUMN ? (
                        <span>{value || "-"}</span>
                      ) : !EDITABLE.has(column) ? (
                        <span title={value} style={{ display: "inline-block", maxWidth: 260, whiteSpace: "nowrap", overflow: "hidden", textOverflow: "ellipsis", verticalAlign: "bottom" }}>
                          {value}
                        </span>
                      ) : (
                        <span style={{ display: "inline-flex", gap: space.xs, alignItems: "baseline", flexWrap: "wrap", minWidth: 180 }}>
                          <span
                            style={{ color: sameAsDecl(column, value) ? colors.muted : undefined }}
                            title={sameAsDecl(column, value) ? P.sameAsDecl : undefined}
                          >
                            {value || <span style={{ color: colors.needCheck }}>{T.noData}</span>}
                          </span>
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
      {/* 사용법 안내는 탭 4 아래에 한 번만(12/01). 여기서는 복사했을 때만 알림 */}
      {grid.copied && <div style={{ fontSize: font.sm, color: colors.muted, marginTop: space.xs }}>{P.gridCopied}</div>}
    </div>
  );
}
