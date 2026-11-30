"use client";
// 화면 ③ 완성된 검역 리스트 표 (검역 리스트 탭 4단계). 담당: KHS
// HS 요청 11/27 "직접 적어서 추가하고 싶다 · 가독성":
// - 칸을 한 번 누르면 바로 입력(Enter 저장 · Esc 취소) → final_value(근거 MANUAL). 빈 칸·입력 필요·검수 필요 칸도. 승인 행은 잠김
// - 기호 대신 글자: '입력 필요' · '확인' · '검수 필요'(→ ②) · '등록'(탭 2 등록 정보에서 채움) · ✎(사람이 입력)
// - 배경색은 2가지만: 입력 필요 = 연노랑, 고른 행 = 연파랑. 사람이 고친 값은 ✎ 표시만
// - 신고건 구분 줄은 한 줄 요약 + [확인할 것 n개 ▸]로 펼치기(같은 경고는 한 번만)
// - 글자 14px · 행 44px, 고정 칸은 체크·상태·B/L·한글 제품명
// 데이터를 만들지 않고 받은 것만 그린다. 저장은 부모가 넘긴 onSave(=PATCH /history/{row_id}).
import { useState, type CSSProperties, type ReactNode } from "react";

import { kindOf } from "@/components/judge/JudgeEvidence";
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
  "확인 필요": "needCheck",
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
  { key: "doc", label: "서류", cols: [BL_COL] },
  { key: "ship", label: "운송", cols: ["모선명", "반입지 코드", "반입일", "입항일", "선적일", "도착항 코드", "선적항 코드", "화물관리번호"] },
  { key: "product", label: "제품", cols: [NAME_COL, "제조사", "영문 제품명", "입수", "카톤 수", "순중량"] },
  { key: "price", label: "가격", cols: ["가격(USD)", "USD 환율", "CI 통화", "가격(수출국)", "CI 통화 환율"] },
  {
    key: "registry",
    label: "등록 정보",
    cols: ["재질 (재질 코드명으로 작성, 가나다 순으로 기재)", "색상", "재질 구분 (깊이·용량·용도)", "실적접수번호 (승인일)"],
  },
  { key: "progress", label: "진행", cols: ["검역 신고일자", "승인번호", "비고"] },
];
const GROUP_OF = new Map(GROUPS.flatMap((g) => g.cols.map((c) => [c, g.key] as const)));
const REGISTRY_SOURCES = new Set(["IMPORT_DECL", "TEST_REPORT", "RULE", "HISTORY"]);
const REGISTRY_LABEL: Record<string, string> = { IMPORT_DECL: "수입신고필증", TEST_REPORT: "시험성적서", RULE: "규칙", HISTORY: "지난 이력" };

const W_CHECK = 34;
const W_STATUS = 168; // 상태 + 쉬운 말 한 줄(HS 요청 11/30)
const W_BL = 140;
const W_NAME = 240;
const LEFT = { check: 0, status: W_CHECK, bl: W_CHECK + W_STATUS, name: W_CHECK + W_STATUS + W_BL };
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
  registry: "/registry/",
  factories: "/registry/factories/",
  upload: "/history/upload/",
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
  onSave: (row: HistoryRow, column: string, value: CellValue) => Promise<void>;
  onDeleteRow: (row: HistoryRow) => void;
  onOpenEvidence: (row: HistoryRow, column: string) => void;
  onMove: (rowId: string, dir: -1 | 1) => void;
  /** ③ 신고건 합치기·되돌리기(HS 결정 11/30) */
  onMergeGroup?: (fromId: string, intoId: string) => void;
  onUndoGroup?: (declarationId: string) => void;
  maxHeight?: string;
}) {
  const [editing, setEditing] = useState<{ rowId: string; col: string; value: string } | null>(null);
  const [saving, setSaving] = useState(false);
  const [err, setErr] = useState("");

  const rest = columns.filter((c) => c !== BL_COL && c !== NAME_COL);
  const order = GROUPS.map((g) => g.key);
  const sorted = [...rest].sort((a, b) => order.indexOf(GROUP_OF.get(a) ?? "progress") - order.indexOf(GROUP_OF.get(b) ?? "progress"));
  const runs: { label: string; span: number }[] = [];
  for (const c of sorted) {
    const g = GROUPS.find((x) => x.key === (GROUP_OF.get(c) ?? "progress"));
    const label = g?.label ?? "";
    const last = runs[runs.length - 1];
    if (last && last.label === label) last.span += 1;
    else runs.push({ label, span: 1 });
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
      await onSave(r, c, v);
      setEditing(null);
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e));
    } finally {
      setSaving(false);
    }
  };

  const renderCell = (r: HistoryRow, c: string, locked: boolean, bg: string, sticky?: CSSProperties) => {
    const f = r.cells[c];
    const origin = locked ? "plain" : originOf(f, c);
    const text = fmtCell(c, shown(f));
    const editable = !locked && !NOT_EDITABLE.has(c);
    const judge = kindOf(c) !== null;
    const isEditing = editing?.rowId === r.row_id && editing.col === c;
    let style: CSSProperties = { ...td, background: bg, cursor: editable ? "text" : "default", ...sticky };
    let tag: ReactNode = null;
    let tip = f?.memo ?? "";
    if (locked) style = { ...style, color: colors.approved };
    else if (origin === "manual") {
      tag = <span style={{ color: colors.edited, fontWeight: 700, marginRight: 4 }} aria-label={L.manual}>✎</span>;
      tip = tip || L.manual;
    } else if (origin === "needInput") {
      style = { ...style, background: colors.needInput };
      tip = tip || L.needInputTip;
    } else if (origin === "check") {
      tag = <Tag fg={colors.needCheck} bg={colors.needCheckSoft}>{L.checkTag}</Tag>;
    } else if (origin === "registry") {
      tag = <Tag fg={LIST_BLUE} bg={colors.primarySoft}>{L.registryTag}</Tag>;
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
              onOpenReview(r.row_id);
            }}
            title={f?.memo || L.blockedTip}
            style={{ color: colors.mismatch, background: "#fff", border: `1px solid ${colors.mismatch}`, fontWeight: 700, fontSize: 12, borderRadius: 999, padding: "1px 8px", cursor: "pointer" }}
          >
            {L.blocked} →
          </button>
        ) : (
          <>
            {tag}
            {empty ? (
              <span style={{ color: origin === "needInput" ? colors.needInputText : colors.muted, fontSize: 13 }}>
                {origin === "needInput" ? L.needInput : emptyHint(f)}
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
      <style>{`.lt-cell{position:relative}.lt-cell .lt-pen{opacity:0;position:absolute;right:4px;top:50%;transform:translateY(-50%);font-size:12px;color:${LIST_BLUE}}.lt-cell:hover{outline:1px solid ${LIST_BLUE};outline-offset:-1px}.lt-cell:hover .lt-pen{opacity:1}`}</style>
      {err && <div style={{ color: colors.mismatch, fontSize: font.sm, padding: `4px ${space.sm}px` }}>{err}</div>}
      <table style={{ borderCollapse: "separate", borderSpacing: 0, minWidth: "100%" }}>
        <thead>
          <tr>
            <th colSpan={4} style={{ ...groupTh, ...stickyCell(0, W_NAME + LEFT.name, colors.bgSubtle, { zIndex: 4, top: 0 }) }}>
              {L.fixed}
            </th>
            {runs.map((g, i) => (
              <th key={`${g.label}-${i}`} colSpan={g.span} style={{ ...groupTh, borderLeft: `2px solid ${colors.border}` }}>
                {g.label}
              </th>
            ))}
            <th style={groupTh} />
          </tr>
          <tr>
            <th style={{ ...th, ...stickyCell(LEFT.check, W_CHECK, colors.bgSubtle, { zIndex: 4, top: HEAD_H }) }} aria-label="선택" />
            <th style={{ ...th, ...stickyCell(LEFT.status, W_STATUS, colors.bgSubtle, { zIndex: 4, top: HEAD_H }) }}>{HOME.status}</th>
            <th style={{ ...th, ...stickyCell(LEFT.bl, W_BL, colors.bgSubtle, { zIndex: 4, top: HEAD_H }) }}>B/L</th>
            <th style={{ ...th, ...stickyCell(LEFT.name, W_NAME, colors.bgSubtle, { zIndex: 4, top: HEAD_H, boxShadow: `2px 0 0 ${colors.border}` }) }}>
              {shortLabel(NAME_COL)}
            </th>
            {sorted.map((c, i) => {
              const first = i === 0 || GROUP_OF.get(sorted[i - 1]) !== GROUP_OF.get(c);
              return (
                <th key={c} title={c} style={{ ...th, borderLeft: first ? `2px solid ${colors.border}` : undefined }}>
                  {shortLabel(c)}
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
                return (
                  <tr key={r.row_id} onClick={() => onOpenReview(r.row_id)} style={{ cursor: "pointer", color: locked ? colors.approved : undefined }}>
                    <td style={{ ...td, ...stickyCell(LEFT.check, W_CHECK, bg) }} onClick={(e) => e.stopPropagation()}>
                      <input type="checkbox" aria-label="행 선택" checked={selected.has(r.row_id)} onChange={(e) => onSelect(r.row_id, e.target.checked)} />
                    </td>
                    <td
                      style={{ ...td, ...stickyCell(LEFT.status, W_STATUS, bg), lineHeight: 1.2 }}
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
                    {renderCell(r, BL_COL, locked, bg, stickyCell(LEFT.bl, W_BL, bg))}
                    {renderCell(r, NAME_COL, locked, bg, stickyCell(LEFT.name, W_NAME, bg, { boxShadow: `2px 0 0 ${colors.border}` }))}
                    {sorted.map((c) => renderCell(r, c, locked, bg))}
                    <td style={{ ...td, background: bg }} onClick={(e) => e.stopPropagation()}>
                      {!locked && (
                        <>
                          <button type="button" className="mini" title={HOME.moveUp} onClick={() => onMove(r.row_id, -1)}>
                            ↑
                          </button>
                          <button type="button" className="mini" title={HOME.moveDown} onClick={() => onMove(r.row_id, 1)}>
                            ↓
                          </button>
                          {r.manual && (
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
