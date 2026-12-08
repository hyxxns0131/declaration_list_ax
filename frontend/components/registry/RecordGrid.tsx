"use client";
// 실적 관리 표(엑셀처럼, HS 요청 12/07). 담당: KHS
// - 칸 고르기(끌기·Shift), 바로 입력·Enter·더블클릭으로 고치기, Ctrl+C/V(탭 구분, 엑셀과 같은 형식), Delete, Ctrl+Z
// - 칸 순서·고칠 수 있는 칸은 백엔드(records_sheet.COLUMNS)가 정한다. 읽기만 칸(검체 재질·부품·색상·실적번호·만료일)은 회색
// - 12/07: 머리글 칸 오른쪽 끝을 끌면 칸 넓이가 바뀐다(엑셀처럼, 넓이는 이 PC 브라우저에 기억). 고칠 때는 칸 글자 전체가 보이게 넓힘
// - 12/07: 회사 실적관리 시트 모양 — 업소(굵게) → ■ 재질 띠(규격 구분) → 머리글 → 실적(최신이 위) → 빈 줄. 칸을 한 번 누르면 바로 고치기
// - 저장하면 onSaved로 표를 다시 읽고 구글 시트 반영을 부른다(부모가 함)
import { keepInView } from "@/components/judge/keepInView";
import { useEffect, useMemo, useRef, useState } from "react";
import type { ClipboardEvent, KeyboardEvent } from "react";

import { colors, font, space } from "@/components/ui/tokens";
import type { RecordCell, RecordLine, RecordTableOut, RecordTableRow } from "@/lib/api/registry";
import { REGISTRY } from "@/lib/text/registry";

const S = REGISTRY.recordSheet;

type Pos = { r: number; c: number };
type Edit = Pos & { text: string };

/** 엑셀 복사 형식: 탭·줄바꿈·따옴표가 있으면 따옴표로 감싼다 */
const MISSING_FILL = "#ff1744"; // 형광 빨강: 진짜 빠진 자료 칸 전체(HS 요청 12/08)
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

const WIDTH: Record<string, number> = {
  제품명: 260,
  "검체 재질": 130,
  부품: 140,
  색상: 160,
  실적접수번호: 120,
  신청일: 96,
  승인일: 96,
  만료일: 96,
  비고: 200,
};

const WIDTH_KEY = "dl_record_col_widths";
const MIN_W = 48;

/** 칸 넓이(머리글 이름 → px). 끌어서 바꾸면 localStorage에 기억 */
function useColumnWidths(cols: string[]) {
  const [w, setW] = useState<Record<string, number>>(() => {
    const base: Record<string, number> = { ...WIDTH };
    if (typeof window === "undefined") return base;
    try {
      return { ...base, ...(JSON.parse(window.localStorage.getItem(WIDTH_KEY) ?? "{}") as Record<string, number>) };
    } catch {
      return base;
    }
  });
  const get = (c: string) => w[c] ?? 120;
  const start = (c: string, x0: number) => {
    const w0 = get(c);
    const onMove = (e: MouseEvent) => setW((p) => ({ ...p, [c]: Math.max(MIN_W, Math.round(w0 + e.clientX - x0)) }));
    const onUp = () => {
      window.removeEventListener("mousemove", onMove);
      window.removeEventListener("mouseup", onUp);
      document.body.style.cursor = "";
      setW((p) => {
        window.localStorage.setItem(WIDTH_KEY, JSON.stringify(p));
        return p;
      });
    };
    document.body.style.cursor = "col-resize";
    window.addEventListener("mousemove", onMove);
    window.addEventListener("mouseup", onUp);
  };
  const total = 34 + cols.reduce((n, c) => n + get(c), 0);
  return { get, start, total };
}

export function RecordGrid({
  table,
  lines,
  onSave,
  onReadonly,
}: {
  table: RecordTableOut;
  /** 업소·재질 띠·머리글·실적·빈 줄(찾기로 거른 것). 고르기·복사·붙여넣기는 실적 줄만 센다 */
  lines: RecordLine[];
  /** 바뀐 칸 저장. 되돌리기를 위해 이전 값도 같이 받는다 */
  onSave: (cells: RecordCell[], before: RecordCell[]) => Promise<void>;
  onReadonly: (cols: string[]) => void;
}) {
  const cols = table.columns;
  const widths = useColumnWidths(cols);
  const rows = useMemo(
    () => lines.filter((x): x is Extract<RecordLine, { kind: "row" }> => x.kind === "row"),
    [lines],
  );
  const [anchor, setAnchor] = useState<Pos>({ r: 0, c: 0 });
  const [focus, setFocus] = useState<Pos>({ r: 0, c: 0 });
  // 방향키로 옮긴 칸이 고정 머리글·고정 칸 밑에 숨지 않게 표를 같이 움직임(12/08 LSY)
  useEffect(() => {
    keepInView(box.current?.querySelector<HTMLElement>(`td[data-gr="${focus.r}"][data-gc="${focus.c}"]`));
  }, [focus]);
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
      // 모델 × 검체 줄: 그 검체·모델만 고친다(HS 12/08). 제품명을 되돌릴 때는 바뀐 이름을 찾아 원래 이름으로
      const at = { sample: row.sample, model: row.model };
      cells.push({ record_no: row.record_no, column: cols[c], value, ...at });
      before.push({
        record_no: row.record_no,
        column: cols[c],
        value: row.values[c],
        ...at,
        ...(cols[c] === "제품명" && row.model !== undefined ? { model: value } : {}),
      });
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
    const soon = row.status === "만료 임박" && cols[c] === "만료일";
    // 진짜 빠진 자료: 칸 전체를 형광 빨강으로 채운다(HS 요청 12/08). 노란 '확인 필요'는 그대로 알약
    const missing = !row.values[c] && !!row.need?.includes(c) && !row.soft?.includes(c);
    return {
      border: "1px solid #b7b7b7",
      outline: isFocus ? `2px solid ${colors.primary}` : undefined,
      outlineOffset: -2,
      padding: "3px 6px",
      fontSize: font.sm,
      whiteSpace: "nowrap" as const,
      overflow: "hidden",
      textOverflow: "ellipsis",
      background: missing ? MISSING_FILL : sel ? colors.primarySoft : soon ? "#f6b26b" : expired ? "#efefef" : canEdit(c) ? colors.bg : colors.bgSubtle,
      color: missing ? "#fff" : expired ? colors.expired : colors.text,
      fontWeight: missing || soon ? 700 : undefined,
      textDecoration: expired ? "line-through" : undefined,
      cursor: canEdit(c) ? "text" : "cell",
      userSelect: "none" as const,
    };
  };

  const span = cols.length + 1;
  let ri = -1; // 실적 줄 번호(고르기·복사 기준)

  return (
    <div
      ref={box}
      tabIndex={0}
      onKeyDown={onKey}
      onPaste={onPaste}
      style={{ overflow: "auto", maxHeight: "75vh", outline: "none", border: `1px solid ${colors.border}` }}
    >
      <table style={{ borderCollapse: "collapse", tableLayout: "fixed", width: widths.total }}>
        <colgroup>
          <col style={{ width: 34 }} />
          {cols.map((h) => (
            <col key={h} style={{ width: widths.get(h) }} />
          ))}
        </colgroup>
        <tbody>
          {lines.map((x, li) => {
            if (x.kind === "blank") {
              return (
                <tr key={li}>
                  <td colSpan={span} style={{ height: 18 }} />
                </tr>
              );
            }
            if (x.kind === "factory") {
              return (
                <tr key={li}>
                  <td colSpan={span} style={{ padding: "6px 4px 2px", fontWeight: 800, fontSize: font.md, color: colors.heading }}>
                    {x.text}
                  </td>
                </tr>
              );
            }
            if (x.kind === "material") {
              return (
                <tr key={li}>
                  <td
                    colSpan={span}
                    style={{ background: `#${x.color}`, border: "1px solid #b7b7b7", padding: "4px 6px", fontWeight: 800 }}
                  >
                    <span style={{ display: "flex", gap: space.sm, alignItems: "baseline" }}>
                      <span>{x.text}</span>
                      {x.spec && <i style={{ marginLeft: "auto", fontWeight: 400, fontSize: font.sm }}>{x.spec}</i>}
                    </span>
                  </td>
                </tr>
              );
            }
            if (x.kind === "header") {
              return (
                <tr key={li}>
                  <td style={{ background: "#cccccc", border: "1px solid #b7b7b7", width: 32 }} />
                  {x.values.map((h, c) => (
                    <th
                      key={h}
                      title={canEdit(c) ? undefined : "고칠 수 없음(실적의 열쇠)"}
                      style={{
                        background: "#cccccc",
                        border: "1px solid #b7b7b7",
                        padding: "4px 6px",
                        fontSize: font.sm,
                        fontWeight: 700,
                        whiteSpace: "nowrap",
                        overflow: "hidden",
                        textOverflow: "ellipsis",
                        color: colors.text,
                        position: "relative",
                      }}
                    >
                      {h}
                      {/* 칸 넓이 바꾸기: 오른쪽 끝을 끌기 */}
                      <span
                        role="separator"
                        aria-orientation="vertical"
                        aria-label={`${h} 칸 넓이`}
                        onMouseDown={(e) => {
                          e.preventDefault();
                          e.stopPropagation();
                          widths.start(h, e.clientX);
                        }}
                        style={{ position: "absolute", top: 0, right: -3, width: 7, height: "100%", cursor: "col-resize", zIndex: 2 }}
                      />
                    </th>
                  ))}
                </tr>
              );
            }
            ri += 1;
            const r = ri;
            const row = x;
            return (
              <tr key={li}>
                <td
                  onMouseDown={() => {
                    setAnchor({ r, c: 0 });
                    setFocus({ r, c: cols.length - 1 });
                    box.current?.focus();
                  }}
                  style={{ background: colors.cardBg, border: "1px solid #b7b7b7", fontSize: font.sm, color: colors.muted, textAlign: "center", cursor: "e-resize" }}
                >
                  {r + 1}
                </td>
                {row.values.map((v, c) => {
                  if (edit && edit.r === r && edit.c === c) {
                    return (
                      <td key={c} data-gr={r} data-gc={c} style={{ ...cellStyle(r, c, row), padding: 0, overflow: "visible", position: "relative" }}>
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
                          // 칸보다 글자가 길면 입력 칸을 넓혀 전체가 보이게(12/07)
                          style={{
                            position: "absolute",
                            left: 0,
                            top: 0,
                            height: "100%",
                            width: Math.min(Math.max(widths.get(cols[c]), (edit.text.length + 3) * 8), 900),
                            zIndex: 5,
                            border: `2px solid ${colors.primary}`,
                            background: colors.bg,
                            padding: "3px 6px",
                            font: "inherit",
                            fontSize: font.sm,
                            outline: "none",
                            boxShadow: "0 2px 8px rgba(0,0,0,.15)",
                          }}
                        />
                      </td>
                    );
                  }
                  return (
                    <td
                      key={c}
                      data-gr={r}
                      data-gc={c}
                      title={v}
                      onMouseDown={(e) => {
                        move({ r, c }, e.shiftKey);
                        setDrag(true);
                        box.current?.focus();
                      }}
                      onMouseEnter={() => drag && setFocus({ r, c })}
                      onClick={(e) => {
                        // 한 번 누르면 바로 고치기(12/07 HS 요청). 끌어서 여러 칸을 골랐거나 Shift면 고르기만
                        if (!e.shiftKey && canEdit(c) && anchor.r === r && anchor.c === c && focus.r === r && focus.c === c) startEdit({ r, c });
                      }}
                      style={cellStyle(r, c, row)}
                    >
                      {v ||
                        (row.need?.includes(c) ? (
                          // 노랑 = 비어도 실적 쓰는 데 문제없음(검체 1개의 부품·색상), 빨강 = 진짜 빠진 자료(HS 요청 12/08)
                          row.soft?.includes(c) ? (
                            <span
                              title={S.softHint}
                              style={{ color: colors.needInputText, background: colors.needInput, fontWeight: 600, padding: "1px 6px", borderRadius: 4 }}
                            >
                              {S.needCheck}
                            </span>
                          ) : (
                            <span title={S.needHint}>{S.needCheck}</span>
                          )
                        ) : null)}
                    </td>
                  );
                })}
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
