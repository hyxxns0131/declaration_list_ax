"use client";
// 탭 5 최종 확인·수정 표 (12/01 팀 결정 — 기업 요청: 버튼 최소화, 담당자는 마지막에 확인).
// - 검역이력 행 전체를 신고건 순서로 보여 주고, 칸에서 바로 고친다(F2·두 번 클릭·글자 입력 → Enter 저장, Esc 취소).
// - 고친 값 = 담당자 확정 값(final_value, 근거 MANUAL). 저장은 기존 PATCH /history/{row_id} 그대로(재판단·신고건 재계산 포함).
// - 버튼 없이: 고치고 몇 초 뒤 결과물 드라이브의 '검역이력_화주사' 시트에 자동 반영(한 방향). 상태는 한 줄로만.
// - 승인된 행·계산 칸(가격(USD)·환율)은 고치지 않는다. 담당: LSY
import { useCallback, useEffect, useRef, useState } from "react";
import type { KeyboardEvent } from "react";

import { useSheetGrid } from "@/components/judge/useSheetGrid";
import { ErrorLine } from "@/components/ui/StateBox";
import { colors, font, space } from "@/components/ui/tokens";
import { patchCell } from "@/lib/api/history";
import { syncHistorySheet } from "@/lib/api/judge";
import type { HistorySheetOut } from "@/lib/api/judge";
import { fmtCell, shown } from "@/lib/format";
import { JUDGE } from "@/lib/text/judge";
import type { CellValue, Declaration, HistoryRow } from "@/lib/types/history";

const F = JUDGE.finalEdit;
const COMPUTED = new Set(["가격(USD)", "USD 환율", "CI 통화 환율"]);
const NUM = new Set(["입수", "카톤 수", "순중량", "가격(수출국)"]);
const SYNC_DELAY_MS = 3000; // 고친 뒤 이만큼 조용하면 시트에 한 번에 반영

const th = { textAlign: "left", padding: "6px 8px", borderBottom: `1px solid ${colors.border}`, fontSize: font.sm, whiteSpace: "nowrap" } as const;
const tdBase = { padding: "4px 8px", borderBottom: `1px solid ${colors.border}`, fontSize: font.sm, whiteSpace: "nowrap", maxWidth: 260, overflow: "hidden", textOverflow: "ellipsis" } as const;

type Line = { row: HistoryRow; group: string };

function toValue(column: string, text: string): CellValue {
  const t = text.trim();
  if (NUM.has(column)) {
    const n = Number(t.replace(/,/g, ""));
    if (t && Number.isFinite(n)) return n;
  }
  return t;
}

export function FinalEditTable({
  shipperId,
  rows,
  decls,
  columns,
}: {
  shipperId: string;
  rows: HistoryRow[];
  decls: Declaration[];
  columns: string[];
}) {
  const [data, setData] = useState<HistoryRow[]>(rows);
  const [editing, setEditing] = useState<{ r: number; c: number; text: string } | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [sync, setSync] = useState<{ state: "idle" | "waiting" | "busy"; out: HistorySheetOut | null }>({ state: "idle", out: null });
  const timer = useRef<number | null>(null);

  useEffect(() => setData(rows), [rows]);

  // 신고건 순서대로, 신고건 밖 행은 맨 뒤
  const byId = new Map(data.map((r) => [r.row_id, r]));
  const lines: Line[] = [];
  const used = new Set<string>();
  decls.forEach((d, i) =>
    d.row_ids.forEach((id) => {
      const r = byId.get(id);
      if (r && !used.has(id)) {
        lines.push({ row: r, group: F.group(i + 1) });
        used.add(id);
      }
    }),
  );
  data.filter((r) => !used.has(r.row_id)).forEach((r) => lines.push({ row: r, group: F.noGroup }));

  const values = lines.map((l) => [l.group, ...columns.map((c) => fmtCell(c, shown(l.row.cells[c])))]);
  const canEdit = (r: number, c: number) => c > 0 && !!lines[r] && lines[r].row.status !== "승인" && !COMPUTED.has(columns[c - 1]);
  const start = (r: number, c: number, text?: string) => {
    if (!canEdit(r, c)) return;
    setEditing({ r, c, text: text ?? String(shown(lines[r].row.cells[columns[c - 1]]) ?? "") });
  };
  const grid = useSheetGrid(values, ({ r, c }) => start(r, c));

  const runSync = useCallback(async () => {
    setSync((s) => ({ ...s, state: "busy" }));
    try {
      setSync({ state: "idle", out: await syncHistorySheet(shipperId) });
    } catch (e) {
      setSync({ state: "idle", out: { ok: false, reason: String((e as Error)?.message ?? e) } });
    }
  }, [shipperId]);

  const schedule = () => {
    if (timer.current) window.clearTimeout(timer.current);
    setSync((s) => ({ ...s, state: "waiting" }));
    timer.current = window.setTimeout(() => void runSync(), SYNC_DELAY_MS);
  };
  useEffect(() => () => {
    if (timer.current) window.clearTimeout(timer.current);
  }, []);

  const save = async () => {
    if (!editing) return;
    const { r, c, text } = editing;
    const line = lines[r];
    const column = columns[c - 1];
    setEditing(null);
    const before = String(shown(line.row.cells[column]) ?? "");
    if (text.trim() === before.trim()) return;
    setError(null);
    try {
      const body = text.trim() === "" && line.row.cells[column]?.final_value != null ? { column, clear: true } : { column, value: toValue(column, text) };
      const updated = await patchCell(line.row.row_id, body);
      setData((d) => d.map((x) => (x.row_id === updated.row_id ? updated : x)));
      schedule();
    } catch (e) {
      setError(e);
    }
  };

  const onKeyDown = (e: KeyboardEvent<HTMLTableElement>) => {
    // 칸을 고른 상태에서 글자를 치면 바로 고치기 시작(엑셀처럼)
    const cur = grid.cur;
    if (!editing && cur && e.key.length === 1 && !e.ctrlKey && !e.metaKey && !e.altKey && canEdit(cur.r, cur.c)) {
      e.preventDefault();
      start(cur.r, cur.c, e.key);
      return;
    }
    grid.onKeyDown(e);
  };

  const status = (() => {
    if (sync.state === "waiting") return { text: F.waiting, color: colors.muted };
    if (sync.state === "busy") return { text: F.syncing, color: colors.muted };
    if (!sync.out) return { text: F.notYet, color: colors.muted };
    if (sync.out.ok) return { text: F.synced(sync.out.title ?? "", sync.out.at ?? ""), color: colors.ok };
    return { text: F.syncFail(sync.out.reason ?? ""), color: colors.needCheck };
  })();

  return (
    <div style={{ display: "grid", gap: space.xs }}>
      <div style={{ fontSize: font.sm, color: status.color }} aria-live="polite">
        {status.text}{" "}
        {sync.out?.ok && sync.out.url && (
          <a href={sync.out.url} target="_blank" rel="noreferrer">
            {F.open}
          </a>
        )}
      </div>
      {error !== null && <ErrorLine error={error} />}
      <div style={{ overflowX: "auto" }}>
        <table ref={grid.ref} onKeyDown={onKeyDown} style={{ borderCollapse: "collapse", minWidth: "100%" }} aria-label={F.label}>
          <thead>
            <tr>
              <th style={th}>{F.groupCol}</th>
              {columns.map((c) => (
                <th key={c} style={{ ...th, color: COMPUTED.has(c) ? colors.muted : colors.text }} title={c}>
                  {c.split(" (")[0]}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {lines.map((l, r) => {
              const newGroup = r === 0 || lines[r - 1].group !== l.group;
              const locked = l.row.status === "승인";
              return (
                <tr key={l.row.row_id} style={{ borderTop: newGroup && r > 0 ? `3px solid ${colors.border}` : undefined, background: locked ? colors.bgSubtle : undefined }}>
                  {values[r].map((v, c) => {
                    const isEdit = editing?.r === r && editing.c === c;
                    const field = c > 0 ? l.row.cells[columns[c - 1]] : undefined;
                    const manual = field?.final_value != null;
                    const check = field?.flag === "need_check" || field?.flag === "mismatch" || field?.flag === "need_input";
                    return (
                      <td
                        key={c}
                        {...grid.cellProps(r, c)}
                        onDoubleClick={() => start(r, c)}
                        title={c === 0 ? undefined : [v, manual ? F.manual : "", check && field?.memo ? field.memo : ""].filter(Boolean).join(" · ")}
                        style={{
                          ...tdBase,
                          outline: "none",
                          cursor: canEdit(r, c) ? "cell" : "default",
                          color: c === 0 || !canEdit(r, c) ? colors.muted : colors.text,
                          fontWeight: c === 0 && newGroup ? 700 : 400,
                          background: check ? colors.needCheckSoft : undefined,
                          boxShadow: grid.selected(r, c) ? `inset 0 0 0 2px ${colors.primary}` : manual ? `inset 3px 0 0 ${colors.edited}` : "none",
                        }}
                      >
                        {isEdit ? (
                          <input
                            autoFocus
                            value={editing.text}
                            aria-label={F.editLabel(columns[c - 1])}
                            onChange={(e) => setEditing({ ...editing, text: e.target.value })}
                            onKeyDown={(e) => {
                              e.stopPropagation(); // 표의 이동 키와 섞이지 않게
                              if (e.key === "Enter") {
                                e.preventDefault();
                                void save();
                              } else if (e.key === "Escape") {
                                setEditing(null);
                              }
                            }}
                            onBlur={() => void save()}
                            style={{ width: "100%", minWidth: 120, font: "inherit", padding: 2 }}
                          />
                        ) : c === 0 && !newGroup ? (
                          ""
                        ) : (
                          v
                        )}
                      </td>
                    );
                  })}
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      <div style={{ fontSize: font.sm, color: colors.muted }}>{F.hint}</div>
    </div>
  );
}
