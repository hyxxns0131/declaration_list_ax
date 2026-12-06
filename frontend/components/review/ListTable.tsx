"use client";
// 화면 ③ 완성된 검역 리스트 표 (검역 리스트 탭 4단계). 담당: KHS
// HS 요청 11/27 "직접 적어서 추가하고 싶다 · 가독성":
// - 칸을 한 번 누르면 바로 입력(Enter 저장 · Esc 취소) → final_value(근거 MANUAL). 빈 칸·입력 필요·검수 필요 칸도. 승인 행은 잠김
// - 기호 대신 글자: '입력 필요' · '확인' · '검수 필요'(→ ②) · '등록'(탭 2 등록 정보에서 채움) · ✎(사람이 입력)
// - 배경색은 2가지만: 입력 필요 = 연노랑, 고른 행 = 연파랑. 사람이 고친 값은 ✎ 표시만
// - 신고건 구분 줄은 한 줄 요약 + [확인할 것 n개 ▸]로 펼치기(같은 경고는 한 번만)
// - 글자 14px · 행 44px, 고정 칸은 체크·상태·B/L·한글 제품명
// 데이터를 만들지 않고 받은 것만 그린다. 저장은 부모가 넘긴 onSave(=PATCH /history/{row_id}).
import { useEffect, useRef, useState, type CSSProperties, type ReactNode } from "react";

import { kindOf } from "@/components/judge/JudgeEvidence";
import { ConflictPicker } from "@/components/review/ConflictPicker";
import { LIST_BLUE, STATE_STYLE } from "@/components/review/listUi";
import { rowIssues, type IssueAction, type RowIssue } from "@/components/review/rowIssues";
import { Badge, type Tone } from "@/components/ui/Badge";
import { colors, font, space } from "@/components/ui/tokens";
import { fmtCell, shown } from "@/lib/format";
import { HOME, ISSUES } from "@/lib/text/home";
import type { CellValue, Declaration, Field, HistoryRow, RowStatus } from "@/lib/types/history";

const L = HOME.listTable;

const STATUS_TONE: Record<RowStatus, Tone> = {
  "자료 추가 필요": "needInput",
  "확인 필요": "mismatch", // 빨강(글자도 함께, HS 요청 12/01)
  "반입 전": "neutral",
  "신청 전": "ok",
  승인: "neutral",
};
const NOT_EDITABLE = new Set(["가격(USD)", "USD 환율", "CI 통화 환율"]);
const NUMERIC = new Set(["입수", "카톤 수", "순중량", "가격(수출국)"]);
const NAME_COL = "한글 제품명(모델넘버)";
const BL_COL = "B/L Number";

/** 칸 묶음. 화면에서만 묶어 보이고, 시트·품목사항 엑셀의 열 순서는 그대로다 */
const GROUPS: { key: string; label: string; cols: string[] }[] = [
  // 검역이력 26칸 + 색상·외색을 모두 보인다(HS 요청 12/01). 묶음: 고정 / 제품 정보 / 운송 / 수량·중량·금액 / 환율 / 신고·진행
  {
    key: "registry",
    label: "제품 정보",
    cols: [
      "제조사",
      "재질 (재질 코드명으로 작성, 가나다 순으로 기재)",
      "색상",
      "외색",
      "재질 구분 (깊이·용량·용도)",
      "실적접수번호 (승인일)",
      "영문 제품명",
    ],
  },
  { key: "doc", label: "서류", cols: [BL_COL] },
  { key: "product", label: "제품", cols: [NAME_COL] },
  { key: "ship", label: "운송", cols: ["모선명", "반입지 코드", "반입일", "입항일", "선적일", "도착항 코드", "선적항 코드", "화물관리번호"] },
  { key: "qty", label: "수량·중량·금액", cols: ["입수", "카톤 수", "순중량", "가격(USD)", "CI 통화", "가격(수출국)"] },
  { key: "fx", label: "환율", cols: ["USD 환율", "CI 통화 환율"] },
  { key: "progress", label: "신고·진행", cols: ["검역 신고일자", "승인번호", "비고"] },
];
const GROUP_OF = new Map(GROUPS.flatMap((g) => g.cols.map((c) => [c, g.key] as const)));
const REGISTRY_SOURCES = new Set(["IMPORT_DECL", "TEST_REPORT", "RULE", "HISTORY"]);
const REGISTRY_LABEL: Record<string, string> = { IMPORT_DECL: "수입신고필증", TEST_REPORT: "시험성적서", RULE: "규칙", HISTORY: "지난 이력" };

const W_CHECK = 34;
const W_STATUS = 168; // 상태 + 쉬운 말 한 줄(HS 요청 11/30)
const W_BL = 140;
const W_NAME = 240;
const HEAD_H = 32;
const ROW_H = 44;

export type Origin = "manual" | "registry" | "blocked" | "needInput" | "check" | "plain";

export function originOf(f: Field | undefined, col: string): Origin {
  if (!f) return "plain";
  const v = shown(f);
  if (f.flag === "mismatch" && (v === null || v === undefined || v === "")) return "blocked";
  if (f.final_value !== null && f.final_value !== undefined) return "manual";
  if (f.evidence.some((e) => e.source === "MANUAL")) return "manual";
  if (f.flag === "need_input") return "needInput";
  if (f.flag === "mismatch" || f.flag === "need_check") return "check";
  if (GROUP_OF.get(col) === "registry" || col === "제조사") {
    if (f.evidence.some((e) => REGISTRY_SOURCES.has(e.source))) return "registry";
  }
  return "plain";
}

/** 제품 정보 칸의 출처 글자(HS 요청 12/01): 2번 탭 등록 / 이력 / 규칙 */
function sourceTag(f: Field | undefined): string {
  const e = f?.evidence.find((x) => REGISTRY_SOURCES.has(x.source));
  if (!e) return L.registryTag;
  if (e.source === "IMPORT_DECL" || e.source === "TEST_REPORT") return L.tagRegistry;
  if (e.source === "HISTORY") return L.tagHistory;
  return L.tagRule;
}

function registryNote(f: Field | undefined): string {
  const e = f?.evidence.find((x) => REGISTRY_SOURCES.has(x.source));
  if (!e) return "";
  return `${L.registryFrom}: ${REGISTRY_LABEL[e.source] ?? e.source}${e.note ? ` · ${e.note}` : ""}`;
}

/** 빈 칸에 '—' 대신 짧은 이유(예: 정밀검사 대상, 등록 정보 없음) */
function emptyHint(f: Field | undefined): string {
  const memo = f?.memo ?? "";
  if (memo.includes("정밀검사 대상")) return L.preciseNeeded;
  if (memo.includes("등록된 실적") || memo.includes("이력 없음")) return L.noRecord;
  if (memo.includes("자료 추가 필요")) return L.needDoc;
  return "—";
}

/** 상태 이유: 어떤 칸 때문에 그 상태인지(짧게). 기준은 core/schema/history.py refresh_status와 같다 */
export function statusReason(r: HistoryRow): { short: string; full: string } {
  const pick = (flags: string[]) =>
    Object.entries(r.cells)
      .filter(([, f]) => flags.includes(f.flag) && (f.final_value === null || f.final_value === undefined))
      .map(([c]) => c.split(" (")[0]);
  if (r.status === "자료 추가 필요") {
    const cols = pick(["need_input"]);
    return { short: cols.slice(0, 2).join("·"), full: L.reasonNeedInput(cols.join(", ")) };
  }
  if (r.status === "확인 필요") {
    const cols = pick(["need_check", "mismatch"]);
    return { short: cols.slice(0, 2).join("·"), full: L.reasonCheck(cols.join(", ")) };
  }
  if (r.status === "반입 전") return { short: "", full: L.reasonBeforeArrival };
  if (r.status === "신청 전") return { short: "", full: L.reasonReady };
  return { short: "", full: L.reasonApproved };
}

const ISSUE_HREF: Partial<Record<IssueAction, string>> = {
  registry: "/judge/", // 12/06: 서류 등록은 전체 등록 사항 맨 위 서류 불러오기로 옮김
  factories: "/", // 해외제조업소 코드 자세히는 만료 알림 아래
  upload: "/judge/",
};

/** 상태 칸의 쉬운 말 한 줄 + 할 곳으로 가는 버튼(글자로, 색만으로 구분하지 않음) */
function IssueLink({
  issue,
  more,
  onEdit,
  onReview,
}: {
  issue: RowIssue;
  more: number;
  onEdit: () => void;
  onReview: () => void;
}) {
  const go = ISSUES.go[issue.action];
  const href = ISSUE_HREF[issue.action];
  const btn: CSSProperties = { border: "none", background: "none", padding: 0, color: LIST_BLUE, fontSize: 11, cursor: "pointer", textDecoration: "underline" };
  return (
    <span style={{ display: "block", fontSize: 11, color: colors.text, marginTop: 2, whiteSpace: "normal" }}>
      {issue.short}
      {more > 0 && <span style={{ color: colors.muted }}> · {ISSUES.more(more)}</span>}
      {go && (
        <span onClick={(e) => e.stopPropagation()} style={{ display: "block" }}>
          {href ? (
            <a href={href} style={btn}>
              → {go}
            </a>
          ) : (
            <button type="button" style={btn} onClick={issue.action === "review" ? onReview : onEdit}>
              → {go}
            </button>
          )}
        </span>
      )}
    </span>
  );
}

function shortLabel(col: string): string {
  return col.split(" (")[0];
}

const COLW_KEY = "dl_list_colw"; // 열 너비(이 PC에만)
const STATUS_KEY = "__status";
const MIN_W = 60;

/** 머리글 오른쪽 끝 손잡이: 끌면 너비가 바뀌고, 두 번 누르면 처음 너비로(새 라이브러리 없이 포인터 이벤트) */
function ColResizer({
  onResize,
  onDone,
  onReset,
  fallback,
  startWidth,
  onStart,
}: {
  onResize: (w: number, start?: Record<string, number>) => Record<string, number> | void;
  onDone: (w: number, last?: Record<string, number>) => void;
  onReset: () => void;
  fallback: number;
  /** 묶음 머리: 시작 너비(그 묶음 열 너비 합) */
  startWidth?: () => number;
  /** 묶음 머리: 시작할 때 열별 너비 */
  onStart?: () => Record<string, number>;
}) {
  return (
    <span
      role="separator"
      aria-orientation="vertical"
      aria-label="너비 바꾸기(끌기), 두 번 누르면 처음대로"
      title="끌어서 너비 바꾸기 · 두 번 누르면 처음대로"
      className="lt-rs"
      onClick={(e) => e.stopPropagation()}
      onDoubleClick={(e) => {
        e.stopPropagation();
        onReset();
      }}
      onPointerDown={(e) => {
        e.preventDefault();
        e.stopPropagation();
        const th = (e.currentTarget.parentElement as HTMLElement | null) ?? null;
        const startW = startWidth ? startWidth() : (th?.getBoundingClientRect().width ?? fallback);
        const base = onStart ? onStart() : undefined;
        const startX = e.clientX;
        let last = startW;
        let lastMap: Record<string, number> | undefined;
        const move = (ev: PointerEvent) => {
          last = Math.max(MIN_W, Math.round(startW + ev.clientX - startX));
          const got = onResize(last, base);
          if (got) lastMap = got;
        };
        const up = () => {
          window.removeEventListener("pointermove", move);
          window.removeEventListener("pointerup", up);
          onDone(last, lastMap);
        };
        window.addEventListener("pointermove", move);
        window.addEventListener("pointerup", up);
      }}
      style={{ position: "absolute", top: 0, right: 0, width: 10, height: "100%", cursor: "col-resize", zIndex: 6, userSelect: "none", touchAction: "none" }}
    />
  );
}

function stickyCell(left: number, width: number, bg: string, extra: CSSProperties = {}): CSSProperties {
  return { position: "sticky", left, width, minWidth: width, maxWidth: width, background: bg, zIndex: 1, ...extra };
}

function Tag({ children, fg, bg }: { children: ReactNode; fg: string; bg: string }) {
  return (
    <span style={{ fontSize: 11, fontWeight: 700, color: fg, background: bg, borderRadius: 6, padding: "1px 6px", marginRight: 6, verticalAlign: "middle" }}>
      {children}
    </span>
  );
}

/** 신고건 한 줄 요약 + 펼치면 확인할 것 목록 (LSY GroupLine 대신 표 안에서 짧게) */
function GroupRow({
  index,
  decl,
  colSpan,
  onSelectGroup,
  mergeTargets,
  onMergeGroup,
  onUndoGroup,
}: {
  index: number;
  decl: Declaration;
  colSpan: number;
  onSelectGroup: (rowIds: string[]) => void;
  /** 합칠 수 있는 다른 신고건 [번호, 화면 이름] */
  mergeTargets: [string, string][];
  onMergeGroup?: (fromId: string, intoId: string) => void;
  onUndoGroup?: (declarationId: string) => void;
}) {
  const [open, setOpen] = useState(false);
  const warns = [...new Set(decl.warnings.map((w) => w.replace(/^\?\s*/, "").trim()).filter(Boolean))];
  const k = decl.key;
  const parts = [k.vessel_key || L.unknown, k.factory_code || L.unknown, k.material || L.unknown].join(" · ");
  return (
    <>
      <tr>
        <td colSpan={colSpan} style={{ background: colors.bgSubtle, borderTop: `2px solid ${colors.border}`, padding: `6px ${space.sm}px`, fontSize: font.md }}>
          <b>{L.decl(index)}</b> <span style={{ color: colors.muted }}>· {parts}</span>
          {decl.manual && (
            <span title={L.manualTip} style={{ marginLeft: space.sm, borderRadius: 999, padding: "1px 8px", fontSize: font.sm, fontWeight: 700, background: STATE_STYLE.manual.bg, color: STATE_STYLE.manual.color }}>
              {L.manualBadge}
            </span>
          )}
          {decl.record_nos.length > 0 && <span style={{ color: colors.muted }}> · {L.records(decl.record_nos.length)}</span>}
          {warns.length > 0 && (
            <button
              type="button"
              aria-expanded={open}
              onClick={() => setOpen(!open)}
              style={{ marginLeft: space.sm, border: `1px solid ${colors.border}`, background: "#fff", borderRadius: 999, padding: "1px 10px", fontSize: font.sm, cursor: "pointer" }}
            >
              {L.declWarn(warns.length)} {open ? "▾" : "▸"}
            </button>
          )}
          <button
            type="button"
            onClick={() => onSelectGroup(decl.row_ids)}
            style={{ marginLeft: space.sm, border: "none", background: "none", color: LIST_BLUE, fontSize: font.sm, cursor: "pointer" }}
          >
            {L.selectGroup}
          </button>
          {onMergeGroup && mergeTargets.length > 0 && (
            <select
              aria-label={L.mergeInto}
              value=""
              onChange={(e) => e.target.value && onMergeGroup(decl.declaration_id, e.target.value)}
              style={{ marginLeft: space.sm, fontSize: font.sm, padding: "1px 4px" }}
            >
              <option value="">{L.mergeInto}</option>
              {mergeTargets.map(([id, label]) => (
                <option key={id} value={id}>
                  {label}
                </option>
              ))}
            </select>
          )}
          {decl.manual && onUndoGroup && (
            <button
              type="button"
              title={L.undoGroupTip}
              onClick={() => onUndoGroup(decl.declaration_id)}
              style={{ marginLeft: space.sm, border: "none", background: "none", color: LIST_BLUE, fontSize: font.sm, cursor: "pointer" }}
            >
              ↺ {L.undoGroup}
            </button>
          )}
        </td>
      </tr>
      {open && (
        <tr>
          <td colSpan={colSpan} style={{ background: colors.bgSubtle, padding: `0 ${space.md}px ${space.sm}px`, fontSize: font.sm, color: colors.text }}>
            <ul style={{ margin: 0, paddingLeft: 18 }}>
              {warns.map((w) => (
                <li key={w}>{w}</li>
              ))}
            </ul>
          </td>
        </tr>
      )}
    </>
  );
}

export function ListTable({
  rows,
  columns,
  declarations,
  selected,
  activeRowId,
  onSelect,
  onSelectGroup,
  onOpenReview,
  onSave,
  onDeleteRow,
  onOpenEvidence,
  onMove,
  onMergeGroup,
  onUndoGroup,
  onResolved,
  maxHeight,
}: {
  rows: HistoryRow[];
  columns: string[];
  declarations: Declaration[];
  selected: Set<string>;
  activeRowId: string | null;
  onSelect: (rowId: string, on: boolean) => void;
  onSelectGroup: (rowIds: string[]) => void;
  onOpenReview: (rowId: string) => void;
  /** 칸 직접 고치기. ③에서는 주지 않는다(HS 결정 12/01: ③은 서류끼리 다른 값 고르기·신고건 조정만) */
  onSave?: (row: HistoryRow, column: string, value: CellValue) => Promise<void>;
  onDeleteRow?: (row: HistoryRow) => void;
  onOpenEvidence: (row: HistoryRow, column: string) => void;
  /** 행 순서 바꾸기·지우기. 4번 탭 최종 확인 표처럼 주지 않으면 버튼을 그리지 않는다 */
  onMove?: (rowId: string, dir: -1 | 1) => void;
  /** ③ 신고건 합치기·되돌리기(HS 결정 11/30) */
  onMergeGroup?: (fromId: string, intoId: string) => void;
  onUndoGroup?: (declarationId: string) => void;
  /** 서류끼리 다른 칸을 그 자리에서 고른 뒤(저장 후) 표를 다시 읽기 */
  onResolved?: () => void;
  maxHeight?: string;
}) {
  const [editing, setEditing] = useState<{ rowId: string; col: string; value: string } | null>(null);
  const [saving, setSaving] = useState(false);
  const [err, setErr] = useState("");
  // 열 너비: 머리글 오른쪽 끝을 끌어서 바꾸고(두 번 누르면 처음대로), 이 PC에 기억한다(HS 요청 12/01)
  const [colW, setColW] = useState<Record<string, number>>({});
  const [picker, setPicker] = useState<{ rowId: string; col: string; x: number; y: number } | null>(null);
  useEffect(() => {
    try {
      const raw = window.localStorage.getItem(COLW_KEY);
      if (raw) setColW(JSON.parse(raw) as Record<string, number>);
    } catch {
      /* 저장된 값이 깨졌으면 기본 너비 */
    }
  }, []);
  const saveW = (next: Record<string, number>) => {
    setColW(next);
    try {
      window.localStorage.setItem(COLW_KEY, JSON.stringify(next));
    } catch {
      /* 저장 못 해도 화면은 동작 */
    }
  };
  const wStatus = colW[STATUS_KEY] ?? W_STATUS;
  const wBl = colW[BL_COL] ?? W_BL;
  const wName = colW[NAME_COL] ?? W_NAME;
  const left = { check: 0, status: W_CHECK, bl: W_CHECK + wStatus, name: W_CHECK + wStatus + wBl };
  const widthOf = (c: string): CSSProperties => {
    const w = colW[c];
    return w ? { width: w, minWidth: w, maxWidth: w } : {};
  };
  const tableRef = useRef<HTMLTableElement | null>(null);
  const widthNow = (c: string): number => {
    const el = tableRef.current?.querySelector(`th[data-col="${CSS.escape(c)}"]`) as HTMLElement | null;
    return el?.getBoundingClientRect().width ?? colW[c] ?? 120;
  };
  const groupHandle = (cols: string[]) => (
    <ColResizer
      fallback={0}
      startWidth={() => cols.reduce((n, c) => n + widthNow(c), 0)}
      onStart={() => Object.fromEntries(cols.map((c) => [c, widthNow(c)]))}
      onResize={(total, start) => {
        const base = start ?? {};
        const sum = Object.values(base).reduce((n, w) => n + w, 0) || 1;
        const next: Record<string, number> = {};
        for (const c of cols) next[c] = Math.max(MIN_W, Math.round(((base[c] ?? 120) * total) / sum));
        setColW((cur) => ({ ...cur, ...next }));
        return next;
      }}
      onDone={(_total, next) => saveW({ ...colW, ...(next ?? {}) })}
      onReset={() => {
        const next = { ...colW };
        for (const c of cols) delete next[c];
        saveW(next);
      }}
    />
  );
  const handle = (c: string, fallback: number) => (
    <ColResizer
      onResize={(w) => {
        setColW((cur) => ({ ...cur, [c]: w }));
      }}
      onDone={(w) => saveW({ ...colW, [c]: w })}
      onReset={() => {
        const next = { ...colW };
        delete next[c];
        saveW(next);
      }}
      fallback={fallback}
    />
  );

  const rest = columns.filter((c) => c !== BL_COL && c !== NAME_COL);
  const order = GROUPS.map((g) => g.key);
  const pos = (c: string) => {
    const g = GROUPS.find((x) => x.key === (GROUP_OF.get(c) ?? "progress"));
    return order.indexOf(g?.key ?? "progress") * 100 + Math.max(0, g?.cols.indexOf(c) ?? 0);
  };
  const sorted = [...rest].sort((a, b) => pos(a) - pos(b));
  const runs: { label: string; span: number; cols: string[] }[] = [];
  for (const c of sorted) {
    const g = GROUPS.find((x) => x.key === (GROUP_OF.get(c) ?? "progress"));
    const label = g?.label ?? "";
    const last = runs[runs.length - 1];
    if (last && last.label === label) {
      last.span += 1;
      last.cols.push(c);
    } else runs.push({ label, span: 1, cols: [c] });
  }

  const byId = new Map(rows.map((r) => [r.row_id, r]));
  const used = new Set<string>();
  const sections: { decl: Declaration | null; rows: HistoryRow[] }[] = [];
  for (const d of declarations) {
    const rs = d.row_ids.map((id) => byId.get(id)).filter((r): r is HistoryRow => Boolean(r));
    rs.forEach((r) => used.add(r.row_id));
    if (rs.length) sections.push({ decl: d, rows: rs });
  }
  const others = rows.filter((r) => !used.has(r.row_id));
  if (others.length) sections.push({ decl: null, rows: others });
  const colSpan = sorted.length + 5;
  let declNo = 0;
  const declLabels: [string, string][] = sections
    .filter((s) => s.decl)
    .map((s, i) => [s.decl?.declaration_id ?? "", L.decl(i + 1)]);

  const th: CSSProperties = {
    overflow: "hidden",
    textOverflow: "ellipsis",
    position: "sticky",
    top: HEAD_H,
    zIndex: 2,
    background: colors.bgSubtle,
    fontSize: font.md,
    fontWeight: 700,
    textAlign: "left",
    padding: `6px ${space.sm}px`,
    borderBottom: `1px solid ${colors.border}`,
    whiteSpace: "nowrap",
  };
  const groupTh: CSSProperties = { ...th, top: 0, height: HEAD_H, color: colors.muted, fontWeight: 600 };
  const td: CSSProperties = {
    padding: `0 ${space.sm}px`,
    height: ROW_H,
    borderBottom: `1px solid ${colors.border}`,
    whiteSpace: "nowrap",
    maxWidth: 240,
    overflow: "hidden",
    textOverflow: "ellipsis",
    fontSize: 14,
  };

  const save = async (r: HistoryRow, c: string, raw: string) => {
    const v: CellValue = NUMERIC.has(c) && raw.trim() !== "" && !Number.isNaN(Number(raw.replace(/,/g, ""))) ? Number(raw.replace(/,/g, "")) : raw;
    setSaving(true);
    setErr("");
    try {
      if (onSave) await onSave(r, c, v);
      setEditing(null);
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e));
    } finally {
      setSaving(false);
    }
  };

  const renderCell = (r: HistoryRow, c: string, locked: boolean, bg: string, sticky?: CSSProperties, red?: Set<string>) => {
    const f = r.cells[c];
    const origin = locked ? "plain" : originOf(f, c);
    const text = fmtCell(c, shown(f));
    const editable = Boolean(onSave) && !locked && !NOT_EDITABLE.has(c);
    const judge = kindOf(c) !== null;
    const isEditing = editing?.rowId === r.row_id && editing.col === c;
    let style: CSSProperties = { ...td, ...(sticky ? {} : widthOf(c)), background: bg, cursor: editable ? "text" : "default", ...sticky };
    let tag: ReactNode = null;
    let tip = f?.memo ?? "";
    if (locked) style = { ...style, color: colors.approved };
    else if (origin === "manual") {
      tag = <span style={{ color: colors.edited, fontWeight: 700, marginRight: 4 }} aria-label={L.manual}>✎</span>;
      tip = tip || L.manual;
    } else if (red?.has(c) && origin !== "blocked") {
      const word = f?.flag === "need_input" ? L.needInput : f?.flag === "mismatch" ? L.conflict : L.checkNeeded;
      style = { ...style, background: colors.mismatchSoft, color: colors.mismatch, boxShadow: `inset 0 0 0 1px ${colors.mismatch}` };
      tag = <Tag fg="#fff" bg={colors.mismatch}>{word}</Tag>;
      tip = tip || word;
    } else if (origin === "needInput") {
      style = { ...style, background: colors.needInput };
      tip = tip || L.needInputTip;
    } else if (origin === "check") {
      tag = <Tag fg={colors.needCheck} bg={colors.needCheckSoft}>{L.checkTag}</Tag>;
    } else if (origin === "registry") {
      tag = <Tag fg={LIST_BLUE} bg={colors.primarySoft}>{sourceTag(f)}</Tag>;
      tip = tip || registryNote(f);
    }
    if (isEditing) {
      return (
        <td key={c} style={{ ...style, padding: 2, overflow: "visible" }} onClick={(e) => e.stopPropagation()}>
          <input
            autoFocus
            aria-label={`${shortLabel(c)} ${L.typeHere}`}
            value={editing.value}
            disabled={saving}
            onChange={(e) => setEditing({ ...editing, value: e.target.value })}
            onKeyDown={(e) => {
              if (e.key === "Enter") void save(r, c, editing.value);
              if (e.key === "Escape") setEditing(null);
            }}
            onBlur={() => !saving && setEditing(null)}
            style={{ width: "100%", minWidth: 120, height: ROW_H - 8, fontSize: 14, border: `2px solid ${LIST_BLUE}`, borderRadius: 6, padding: "0 6px" }}
          />
        </td>
      );
    }
    const empty = text === "" || text === "-";
    return (
      <td
        key={c}
        className={editable ? "lt-cell" : undefined}
        style={style}
        title={[text, NOT_EDITABLE.has(c) ? HOME.computed : tip, editable ? L.clickToType : "", locked ? HOME.locked : ""].filter(Boolean).join(" · ")}
        onClick={(e) => {
          if (!editable) return;
          e.stopPropagation();
          const cur = shown(f);
          setEditing({ rowId: r.row_id, col: c, value: cur === null || cur === undefined ? "" : String(cur) });
        }}
      >
        {origin === "blocked" ? (
          <button
            type="button"
            onClick={(e) => {
              e.stopPropagation();
              // 서류끼리 다른 칸: 그 자리에서 서류별 값을 골라 저장(HS 요청 12/01). onResolved가 없으면 자세히 보기
              if (onResolved) setPicker({ rowId: r.row_id, col: c, x: e.clientX, y: e.clientY });
              else onOpenReview(r.row_id);
            }}
            title={f?.memo || L.blockedTip}
            style={{ color: colors.mismatch, background: colors.mismatchSoft, border: `1px solid ${colors.mismatch}`, fontWeight: 800, fontSize: 12, borderRadius: 999, padding: "1px 8px", cursor: "pointer" }}
          >
            ■ {L.conflict}
          </button>
        ) : (
          <>
            {tag}
            {empty ? (
              <span style={{ color: red?.has(c) ? colors.mismatch : origin === "needInput" ? colors.needInputText : colors.muted, fontSize: 13 }}>
                {red?.has(c) ? emptyHint(f).replace("—", "") : origin === "needInput" ? L.needInput : emptyHint(f)}
              </span>
            ) : (
              text
            )}
          </>
        )}
        {c === NAME_COL && r.part_lines.length > 0 && (
          <span title={r.part_lines.join("\n")} style={{ color: colors.muted, fontSize: font.sm }}>
            {" "}({r.part_lines.length}줄)
          </span>
        )}
        {judge && (
          <button
            type="button"
            aria-label={L.evidence}
            title={L.evidence}
            onClick={(e) => {
              e.stopPropagation();
              onOpenEvidence(r, c);
            }}
            style={{ border: "none", background: "none", color: colors.primary, cursor: "pointer", padding: "0 2px", fontSize: 12 }}
          >
            {L.evidenceShort}
          </button>
        )}
        {editable && <span className="lt-pen" aria-hidden>✎</span>}
      </td>
    );
  };

  return (
    <div style={{ overflow: "auto", maxHeight: maxHeight ?? "none", border: `1px solid ${colors.border}`, borderRadius: 12, background: "#fff" }}>
      <style>{`.lt-cell{position:relative}.lt-cell .lt-pen{opacity:0;position:absolute;right:4px;top:50%;transform:translateY(-50%);font-size:12px;color:${LIST_BLUE}}.lt-cell:hover{outline:1px solid ${LIST_BLUE};outline-offset:-1px}.lt-cell:hover .lt-pen{opacity:1}.lt-rs:hover,.lt-rs:active{background:linear-gradient(to right,transparent 7px,${LIST_BLUE} 7px,${LIST_BLUE} 10px)}`}</style>
      {err && <div style={{ color: colors.mismatch, fontSize: font.sm, padding: `4px ${space.sm}px` }}>{err}</div>}
      {picker && (
        <ConflictPicker
          rowId={picker.rowId}
          column={picker.col}
          x={picker.x}
          y={picker.y}
          onClose={() => setPicker(null)}
          onSaved={() => onResolved?.()}
          onDetail={() => {
            onOpenReview(picker.rowId);
            setPicker(null);
          }}
        />
      )}
      <table ref={tableRef} style={{ borderCollapse: "separate", borderSpacing: 0, minWidth: "100%" }}>
        <thead>
          <tr>
            <th colSpan={4} style={{ ...groupTh, ...stickyCell(0, wName + left.name, colors.bgSubtle, { zIndex: 4, top: 0 }) }}>
              {L.fixed}
              {groupHandle([STATUS_KEY, BL_COL, NAME_COL])}
            </th>
            {runs.map((g, i) => (
              <th key={`${g.label}-${i}`} colSpan={g.span} style={{ ...groupTh, borderLeft: `2px solid ${colors.border}` }}>
                {g.label}
                {groupHandle(g.cols)}
              </th>
            ))}
            <th style={groupTh} />
          </tr>
          <tr>
            <th style={{ ...th, ...stickyCell(left.check, W_CHECK, colors.bgSubtle, { zIndex: 4, top: HEAD_H }) }} aria-label="선택" />
            <th data-col={STATUS_KEY} style={{ ...th, ...stickyCell(left.status, wStatus, colors.bgSubtle, { zIndex: 4, top: HEAD_H }) }}>{HOME.status}
              {handle(STATUS_KEY, W_STATUS)}
            </th>
            <th data-col={BL_COL} style={{ ...th, ...stickyCell(left.bl, wBl, colors.bgSubtle, { zIndex: 4, top: HEAD_H }) }}>
              B/L
              {handle(BL_COL, W_BL)}
            </th>
            <th data-col={NAME_COL} style={{ ...th, ...stickyCell(left.name, wName, colors.bgSubtle, { zIndex: 4, top: HEAD_H, boxShadow: `2px 0 0 ${colors.border}` }) }}>
              {shortLabel(NAME_COL)}
              {handle(NAME_COL, W_NAME)}
            </th>
            {sorted.map((c, i) => {
              const first = i === 0 || GROUP_OF.get(sorted[i - 1]) !== GROUP_OF.get(c);
              return (
                <th key={c} data-col={c} title={c} style={{ ...th, ...widthOf(c), borderLeft: first ? `2px solid ${colors.border}` : undefined }}>
                  {shortLabel(c)}
                  {handle(c, 120)}
                </th>
              );
            })}
            <th style={th} aria-label="행 이동·삭제" />
          </tr>
        </thead>
        <tbody>
          {sections.map((sec, si) => {
            if (sec.decl) declNo += 1;
            return [
              sec.decl ? (
                <GroupRow
                  key={`g-${sec.decl.declaration_id}`}
                  index={declNo}
                  decl={sec.decl}
                  colSpan={colSpan}
                  onSelectGroup={onSelectGroup}
                  mergeTargets={declLabels.filter(([id]) => id !== sec.decl?.declaration_id)}
                  onMergeGroup={onMergeGroup}
                  onUndoGroup={onUndoGroup}
                />
              ) : (
                <tr key={`g-rest-${si}`}>
                  <td colSpan={colSpan} style={{ background: colors.bgSubtle, fontSize: font.md, padding: `6px ${space.sm}px`, borderTop: `2px solid ${colors.border}` }}>
                    {L.restGroup}
                  </td>
                </tr>
              ),
              ...sec.rows.map((r) => {
                const locked = r.status === "승인";
                const active = r.row_id === activeRowId;
                const bg = active ? colors.primarySoft : "#fff";
                const issues = rowIssues(r);
                const first = issues[0];
                const red = locked ? undefined : new Set(issues.map((i) => i.column));
                return (
                  <tr key={r.row_id} onClick={() => onOpenReview(r.row_id)} style={{ cursor: "pointer", color: locked ? colors.approved : undefined }}>
                    <td style={{ ...td, ...stickyCell(left.check, W_CHECK, bg) }} onClick={(e) => e.stopPropagation()}>
                      <input type="checkbox" aria-label="행 선택" checked={selected.has(r.row_id)} onChange={(e) => onSelect(r.row_id, e.target.checked)} />
                    </td>
                    <td
                      style={{ ...td, ...stickyCell(left.status, wStatus, bg), lineHeight: 1.2 }}
                      title={issues.length ? issues.map((i) => `• ${i.text}`).join("\n") : statusReason(r).full}
                    >
                      <Badge tone={STATUS_TONE[r.status]}>
                        {locked ? "🔒 " : ""}
                        {r.status}
                      </Badge>
                      {/* 무엇이 문제인지 쉬운 말 + 누르면 할 곳으로(HS 요청 11/30). 전체 문장은 마우스를 올리면 */}
                      {first && !locked && (
                        <IssueLink
                          issue={first}
                          more={issues.length - 1}
                          onEdit={() => {
                            const f = r.cells[first.column];
                            setEditing({ rowId: r.row_id, col: first.column, value: f ? String(shown(f) ?? "") : "" });
                          }}
                          onReview={() => onOpenReview(r.row_id)}
                        />
                      )}
                      {!first && statusReason(r).short && (
                        <span style={{ display: "block", fontSize: 11, color: colors.muted, overflow: "hidden", textOverflow: "ellipsis" }}>
                          {statusReason(r).short}
                        </span>
                      )}
                      {r.manual && (
                        <span style={{ display: "block", fontSize: 11, color: colors.edited, fontWeight: 700 }}>{L.manualRow}</span>
                      )}
                    </td>
                    {renderCell(r, BL_COL, locked, bg, stickyCell(left.bl, wBl, bg), red)}
                    {renderCell(r, NAME_COL, locked, bg, stickyCell(left.name, wName, bg, { boxShadow: `2px 0 0 ${colors.border}` }), red)}
                    {sorted.map((c) => renderCell(r, c, locked, bg, undefined, red))}
                    <td style={{ ...td, background: bg }} onClick={(e) => e.stopPropagation()}>
                      {!locked && onMove && (
                        <>
                          <button type="button" className="mini" title={HOME.moveUp} onClick={() => onMove(r.row_id, -1)}>
                            ↑
                          </button>
                          <button type="button" className="mini" title={HOME.moveDown} onClick={() => onMove(r.row_id, 1)}>
                            ↓
                          </button>
                          {r.manual && onDeleteRow && (
                            <button
                              type="button"
                              onClick={() => onDeleteRow(r)}
                              style={{ marginLeft: 6, border: "none", background: "none", color: colors.mismatch, cursor: "pointer", fontSize: 12 }}
                            >
                              {L.deleteRow}
                            </button>
                          )}
                        </>
                      )}
                    </td>
                  </tr>
                );
              }),
            ];
          })}
        </tbody>
      </table>
    </div>
  );
}
