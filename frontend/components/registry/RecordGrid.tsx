"use client";
// 실적 관리 표(엑셀처럼, HS 요청 12/07). 담당: KHS
// - 칸 고르기(끌기·Shift), 바로 입력·Enter·더블클릭으로 고치기, Ctrl+C/V(탭 구분, 엑셀과 같은 형식), Delete, Ctrl+Z
// - 칸 순서·고칠 수 있는 칸은 백엔드(records_sheet.COLUMNS)가 정한다. 계산 칸(실적번호·상태·만료일·서류검사 내역)은 회색, 읽기만
// - 저장하면 onSaved로 표를 다시 읽고 구글 시트 반영을 부른다(부모가 함)
import { useEffect, useMemo, useRef, useState } from "react";
import type { ClipboardEvent, KeyboardEvent } from "react";

import { colors, font } from "@/components/ui/tokens";
import type { RecordCell, RecordTableOut, RecordTableRow } from "@/lib/api/registry";

type Pos = { r: number; c: number };
type Edit = Pos & { text: string };

/** 엑셀 복사 형식: 탭·줄바꿈·따옴표가 있으면 따옴표로 감싼다 */
const tsvCell = (v: string) => (/[\t\n"]/.test(v) ? `"${v.replace(/"/g, '""')}"` : v);
export const toTsv = (rows: string[][]) => rows.map((r) => r.map(tsvCell).join("\t")).join("\n");

/** 엑셀에서 붙여 넣은 글자 → 2차원(따옴표 안 줄바꿈 지원) */
export function parseTsv(text: string): string[][] {
  const out: string[][] = [];
  let row: string[] = [];
  let cur = "";
  let quoted = false;
  const s = text.replace(/\r\n?/g, "\n").replace(/\n$/, "");
  for (let i = 0; i < s.length; i++) {
    const ch = s[i];
    if (quoted) {
      if (ch === '"' && s[i + 1] === '"') {
        cur += '"';
        i++;
      } else if (ch === '"') quoted = false;
      else cur += ch;
    } else if (ch === '"' && cur === "") quoted = true;
    else if (ch === "\t") {
      row.push(cur);
      cur = "";
    } else if (ch === "\n") {
      row.push(cur);
      out.push(row);
      row = [];
      cur = "";
    } else cur += ch;
  }
  row.push(cur);
  out.push(row);
  return out;
}

const STATUS_STYLE: Record<string, { bg: string; fg: string }> = {
  유효: { bg: colors.okSoft, fg: colors.ok },
  "만료 임박": { bg: colors.editedSoft, fg: colors.edited },
  만료: { bg: colors.bgSubtle, fg: colors.expired },
};
const WIDTH: Record<string, number> = {
  실적접수번호: 120,
  상태: 76,
  "해외제조업소 코드": 120,
  "해외제조업소 회사명": 180,
  "해외제조업소 주소": 240,
  재질: 220,
  "재질 구분": 90,
  품명: 120,
  "실적 인정 모델": 200,
  신청일: 96,
  승인일: 96,
  만료일: 96,
  "서류검사 내역": 200,
  메모: 200,
};

export function RecordGrid({
  table,
  rows,
  onSave,
  onReadonly,
}: {
  table: RecordTableOut;
  rows: RecordTableRow[];
  /** 바뀐 칸 저장. 되돌리기를 위해 이전 값도 같이 받는다 */
  onSave: (cells: RecordCell[], before: RecordCell[]) => Promise<void>;
  onReadonly: (cols: string[]) => void;
}) {
  const cols = table.columns;
  const [anchor, setAnchor] = useState<Pos>({ r: 0, c: 0 });
  const [focus, setFocus] = useState<Pos>({ r: 0, c: 0 });
  const [edit, setEditState] = useState<Edit | null>(null);
  // 지금 고치는 칸(Enter 뒤 blur로 두 번 저장되지 않게 ref로도 들고 있음)
  const editRef = useRef<Edit | null>(null);
  const setEdit = (e: Edit | null) => {
    editRef.current = e;
    setEditState(e);
  };
  const [drag, setDrag] = useState(false);
  const undo = useRef<RecordCell[][]>([]);
  const box = useRef<HTMLDivElement>(null);

  const canEdit = (c: number) => Boolean(table.editable[cols[c]]);
  const clamp = (p: Pos): Pos => ({
    r: Math.max(0, Math.min(rows.length - 1, p.r)),
    c: Math.max(0, Math.min(cols.length - 1, p.c)),
  });
  const range = useMemo(
    () => ({
      r0: Math.min(anchor.r, focus.r),
      r1: Math.max(anchor.r, focus.r),
      c0: Math.min(anchor.c, focus.c),
      c1: Math.max(anchor.c, focus.c),
    }),
    [anchor, focus],
  );
  const inRange = (r: number, c: number) => r >= range.r0 && r <= range.r1 && c >= range.c0 && c <= range.c1;

  useEffect(() => {
    // 거르기로 줄 수가 줄면 고른 칸을 안으로
    setAnchor((p) => clamp(p));
    setFocus((p) => clamp(p));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [rows.length]);
  useEffect(() => {
    const up = () => setDrag(false);
    window.addEventListener("mouseup", up);
    return () => window.removeEventListener("mouseup", up);
  }, []);

  const move = (p: Pos, extend = false) => {
    const q = clamp(p);
    setFocus(q);
    if (!extend) setAnchor(q);
  };

  /** 칸 여러 개 저장(고칠 수 없는 칸은 빼고 알림). 같은 값은 보내지 않는다 */
  const save = async (changes: { r: number; c: number; value: string }[]) => {
    const skipped = new Set<string>();
    const cells: RecordCell[] = [];
    const before: RecordCell[] = [];
    for (const { r, c, value } of changes) {
      const row = rows[r];
      if (!row || c >= cols.length) continue;
      if (!canEdit(c)) {
        skipped.add(cols[c]);
        continue;
      }
      if (row.values[c] === value) continue;
      cells.push({ record_no: row.record_no, column: cols[c], value });
      before.push({ record_no: row.record_no, column: cols[c], value: row.values[c] });
    }
    if (skipped.size) onReadonly([...skipped]);
    if (!cells.length) return;
    undo.current.push(before);
    await onSave(cells, before);
  };

  const commit = async (next?: Pos) => {
    const e = editRef.current;
    if (!e) return;
    setEdit(null);
    if (next) move(next);
    box.current?.focus();
    await save([{ r: e.r, c: e.c, value: e.text }]);
  };

  const startEdit = (p: Pos, text?: string) => {
    if (!canEdit(p.c)) {
      onReadonly([cols[p.c]]);
      return;
    }
    setEdit({ ...p, text: text ?? rows[p.r]?.values[p.c] ?? "" });
  };

  const selected = () => {
    const out: string[][] = [];
    for (let r = range.r0; r <= range.r1; r++) out.push(rows[r].values.slice(range.c0, range.c1 + 1));
    return out;
  };

  const onKey = async (e: KeyboardEvent<HTMLDivElement>) => {
    if (edit || !rows.length) return;
    const mod = e.ctrlKey || e.metaKey;
    const k = e.key;
    const arrows: Record<string, Pos> = {
      ArrowUp: { r: -1, c: 0 },
      ArrowDown: { r: 1, c: 0 },
      ArrowLeft: { r: 0, c: -1 },
      ArrowRight: { r: 0, c: 1 },
    };
    if (arrows[k]) {
      e.preventDefault();
      move({ r: focus.r + arrows[k].r, c: focus.c + arrows[k].c }, e.shiftKey);
    } else if (k === "Tab") {
      e.preventDefault();
      move({ r: focus.r, c: focus.c + (e.shiftKey ? -1 : 1) });
    } else if (k === "Enter" || k === "F2") {
      e.preventDefault();
      startEdit(focus);
    } else if (k === "Delete" || k === "Backspace") {
      e.preventDefault();
      const ch: { r: number; c: number; value: string }[] = [];
      for (let r = range.r0; r <= range.r1; r++)
        for (let c = range.c0; c <= range.c1; c++) if (canEdit(c)) ch.push({ r, c, value: "" });
      await save(ch);
    } else if (mod && k.toLowerCase() === "c") {
      e.preventDefault();
      await navigator.clipboard.writeText(toTsv(selected())).catch(() => undefined);
    } else if (mod && k.toLowerCase() === "a") {
      e.preventDefault();
      setAnchor({ r: 0, c: 0 });
      setFocus({ r: rows.length - 1, c: cols.length - 1 });
    } else if (mod && k.toLowerCase() === "z") {
      e.preventDefault();
      const last = undo.current.pop();
      if (last?.length) await onSave(last, []);
    } else if (!mod && !e.altKey && k.length === 1) {
      e.preventDefault();
      startEdit(focus, k);
    }
  };

  const onPaste = async (e: ClipboardEvent<HTMLDivElement>) => {
    if (edit) return;
    e.preventDefault();
    const grid = parseTsv(e.clipboardData.getData("text/plain"));
    // 한 칸만 복사해 여러 칸을 골랐으면 고른 칸 모두에 같은 값(엑셀과 같음)
    const single = grid.length === 1 && grid[0].length === 1;
    const ch: { r: number; c: number; value: string }[] = [];
    if (single && (range.r1 > range.r0 || range.c1 > range.c0)) {
      for (let r = range.r0; r <= range.r1; r++)
        for (let c = range.c0; c <= range.c1; c++) ch.push({ r, c, value: grid[0][0] });
    } else {
      grid.forEach((line, i) =>
        line.forEach((value, j) => {
          const r = range.r0 + i;
          const c = range.c0 + j;
          if (r < rows.length && c < cols.length) ch.push({ r, c, value });
        }),
      );
      move({ r: range.r0, c: range.c0 });
      setFocus(clamp({ r: range.r0 + grid.length - 1, c: range.c0 + Math.max(...grid.map((g) => g.length)) - 1 }));
    }
    await save(ch);
  };

  const cellStyle = (r: number, c: number, row: RecordTableRow) => {
    const sel = inRange(r, c);
    const isFocus = focus.r === r && focus.c === c;
    const expired = row.status === "만료";
    return {
      border: `1px solid ${colors.border}`,
      outline: isFocus ? `2px solid ${colors.primary}` : undefined,
      outlineOffset: -2,
      padding: "3px 6px",
      fontSize: font.sm,
      whiteSpace: "nowrap" as const,
      overflow: "hidden",
      textOverflow: "ellipsis",
      maxWidth: WIDTH[cols[c]] ?? 140,
      minWidth: Math.min(WIDTH[cols[c]] ?? 100, 120),
      background: sel ? colors.primarySoft : canEdit(c) ? colors.bg : colors.bgSubtle,
      color: expired ? colors.expired : colors.text,
      textDecoration: expired && cols[c] === "실적접수번호" ? "line-through" : undefined,
      cursor: "cell",
      userSelect: "none" as const,
    };
  };

  return (
    <div
      ref={box}
      tabIndex={0}
      onKeyDown={onKey}
      onPaste={onPaste}
      style={{ overflow: "auto", maxHeight: "70vh", outline: "none", border: `1px solid ${colors.border}` }}
    >
      <table style={{ borderCollapse: "collapse", tableLayout: "auto" }}>
        <thead>
          <tr>
            <th style={{ position: "sticky", top: 0, left: 0, zIndex: 3, background: colors.cardBg, border: `1px solid ${colors.border}`, width: 36 }} />
            {cols.map((h, c) => (
              <th
                key={h}
                title={canEdit(c) ? undefined : "계산 값(고칠 수 없음)"}
                onMouseDown={() => {
                  setAnchor({ r: 0, c });
                  setFocus({ r: rows.length - 1, c });
                  box.current?.focus();
                }}
                style={{
                  position: "sticky",
                  top: 0,
                  zIndex: 2,
                  background: colors.cardBg,
                  border: `1px solid ${colors.border}`,
                  padding: "4px 6px",
                  fontSize: font.sm,
                  fontWeight: 700,
                  color: canEdit(c) ? colors.text : colors.muted,
                  whiteSpace: "nowrap",
                  cursor: "s-resize",
                }}
              >
                {h}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row, r) => (
            <tr key={row.record_no}>
              <td
                onMouseDown={() => {
                  setAnchor({ r, c: 0 });
                  setFocus({ r, c: cols.length - 1 });
                  box.current?.focus();
                }}
                style={{ position: "sticky", left: 0, zIndex: 1, background: colors.cardBg, border: `1px solid ${colors.border}`, fontSize: font.sm, color: colors.muted, textAlign: "center", cursor: "e-resize" }}
              >
                {r + 1}
              </td>
              {row.values.map((v, c) => {
                const st = cols[c] === "상태" ? STATUS_STYLE[v] : undefined;
                if (edit && edit.r === r && edit.c === c) {
                  return (
                    <td key={c} style={{ ...cellStyle(r, c, row), padding: 0 }}>
                      <input
                        autoFocus
                        value={edit.text}
                        onChange={(e) => setEdit({ ...edit, text: e.target.value })}
                        onBlur={() => void commit()}
                        onKeyDown={(e) => {
                          if (e.key === "Enter") {
                            e.preventDefault();
                            void commit({ r: r + 1, c });
                          } else if (e.key === "Tab") {
                            e.preventDefault();
                            void commit({ r, c: c + (e.shiftKey ? -1 : 1) });
                          } else if (e.key === "Escape") {
                            setEdit(null);
                            box.current?.focus();
                          }
                        }}
                        style={{ width: "100%", minWidth: WIDTH[cols[c]] ?? 120, border: "none", padding: "3px 6px", font: "inherit", fontSize: font.sm, outline: "none" }}
                      />
                    </td>
                  );
                }
                return (
                  <td
                    key={c}
                    title={v}
                    onMouseDown={(e) => {
                      move({ r, c }, e.shiftKey);
                      setDrag(true);
                      box.current?.focus();
                    }}
                    onMouseEnter={() => drag && setFocus({ r, c })}
                    onDoubleClick={() => startEdit({ r, c })}
                    style={cellStyle(r, c, row)}
                  >
                    {st ? (
                      <span style={{ background: st.bg, color: st.fg, borderRadius: 8, padding: "0 6px", fontWeight: 700 }}>{v}</span>
                    ) : (
                      v
                    )}
                  </td>
                );
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
