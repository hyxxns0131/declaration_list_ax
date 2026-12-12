"use client";
// 최종 확인 표(탭 4 › 품목사항 내려받기) (12/01 팀 결정 — 기업 요청: 버튼 최소화, 담당자는 마지막에 확인).
// - 검역이력 행 전체를 신고건 순서로 보여 주고, 칸에서 바로 고친다(글자 입력·두 번 클릭·F2 → Enter 저장, Esc 취소).
// - 고친 값 = 담당자 확정 값(final_value, 근거 MANUAL). 저장은 기존 PATCH /history/{row_id} 그대로(재판단·신고건 재계산 포함).
// - 버튼 없이: 고치고 몇 초 뒤 결과물 드라이브의 '검역이력_화주사' 시트에 자동 반영(한 방향). 상태는 한 줄로만.
// - 승인된 행·계산 칸(가격(USD)·환율)은 고치지 않는다.
// - 행이 많을 때(화주당 100~400행): 거르기(찾기·확인할 것만·승인 행), 머리글·왼쪽 두 칸 고정, 줄마다 따로 그림
//   (칸을 옮길 때 바뀐 줄만 다시 그린다 — 400행에서 방향키가 느리던 것, 12/01). 담당: LSY
import { SetConnector } from "@/components/judge/SetConnector";
import { useRouter } from "next/navigation";
import { memo, useCallback, useEffect, useMemo, useRef, useState } from "react";
import type { ClipboardEvent, CSSProperties, DragEvent, KeyboardEvent, MouseEvent } from "react";

import { GrabMenu } from "@/components/judge/GrabMenu";
import { InfoTip } from "@/components/judge/InfoTip";
import { onHistorySync, scheduleHistorySync, watchSheetChecks } from "@/components/judge/historySync";
import { ItemSheetButton } from "@/components/judge/ItemSheetButton";
import { diffValue, fixedDiffColumn, shipperDiffColumn } from "@/components/judge/groupDiff";
import { getShipper } from "@/lib/api/settings";
import { materialColorMap } from "@/components/judge/materialColors";
import { RowFilter, emptyFilter, passes } from "@/components/judge/RowFilter";
import type { RowFilterState } from "@/components/judge/RowFilter";
import { toTsv } from "@/components/judge/useSheetGrid";
import { Button } from "@/components/ui/Button";
import { ErrorLine } from "@/components/ui/StateBox";
import { colors, font, space } from "@/components/ui/tokens";
import { getEditChecks, moveToGroup, patchCell, restoreGroupsApi, undoGroups } from "@/lib/api/history";
import type { EditChecks, EditLevel } from "@/lib/api/history";
import { getDeclarations, getHistorySheetLink } from "@/lib/api/judge";
import type { HistorySheetOut } from "@/lib/api/judge";
import { fmtCell, shown } from "@/lib/format";
import { useDragAutoScroll } from "@/components/judge/autoScroll";
import { keepInView } from "@/components/judge/keepInView";
import { COL_LINE, GROUP_LINE, HEAD_LINE, ROW_LINE } from "@/components/judge/rowLine";
import { YELLOW_BG, YELLOW_INK, YELLOW_MARK, cellLevel, useRequiredColumns } from "@/components/judge/cellLevel";
import type { RequiredColumns } from "@/lib/api/judge";
import { JUDGE } from "@/lib/text/judge";
import type { CellValue, Declaration, HistoryRow } from "@/lib/types/history";

const F = JUDGE.finalEdit;
const COMPUTED = new Set(["가격(USD)", "USD 환율", "CI 통화 환율"]);
const NUM = new Set(["입수", "카톤 수", "순중량", "가격(수출국)"]);
const MATERIAL_COL = "재질 (재질 코드명으로 작성, 가나다 순으로 기재)";

const th = {
  textAlign: "left",
  padding: "6px 8px",
  borderBottom: `1px solid ${HEAD_LINE}`, // 머리글 아래 진하게(12/08 기업 피드백)
  borderRight: `1px solid ${COL_LINE}`,
  fontSize: font.sm,
  whiteSpace: "nowrap",
  position: "sticky",
  top: 0,
  background: "#d9d9d9", // 검역이력 머리글 회색(엑셀·구글 시트와 같게, 12/08 기업 피드백)
  zIndex: 2,
} as const;
// 왼쪽 고정 칸: 신고건·B/L (가로로 넘겨도 어느 행인지 보이게)
// 맨 왼쪽 = 구분 칸(엑셀 복사·선택 대상 아님, 12/08 LSY), 그 오른쪽 = 신고건 칸. 둘 다 고정
const STICKY_LEFT: (number | string)[] = ["var(--dw, 110px)"];
const stickyCol = (c: number, bg: string) =>
  c < STICKY_LEFT.length ? ({ position: "sticky", left: STICKY_LEFT[c], background: bg, zIndex: 3, boxSizing: "border-box" } as const) : {};
// 신고건 칸 고정 너비 + 그 옆 구분 칸(따로 한 칸, 12/04 LSY): 둘 다 왼쪽 고정, 구분 오른쪽에 진한 선으로 B/L과 나눔
// 머리글 오른쪽 끝을 끌어 바꿀 수 있음(표의 CSS 변수 --gw·--dw, 12/08 LSY). 구분 칸 기본은 좁게(170 → 110)
// 고른 범위 칠(엑셀 선택 색처럼 연한 파랑)
const SEL_BG = "#e6effc"; // 고른 범위 채움(연하게, 12/09)
const SEL_EDGE = "#1a73e8"; // 고른 범위 바깥 선
// 고친 칸 표시(HS 지시 12/09): 한 칸에 테두리 하나, 오류 > 참고 > 문제 없음. LSY 판단 배경색은 그대로 둔다
// 오류 = 굵은 빨간 실선 + 오른쪽 위 빨간 세모 + ⛔, 참고 = 얇은 빨간 점선, 고쳤고 문제없음 = 초록
const EDIT_RED = "#b3261e";
const EDIT_GREEN = "#2e7d32";
const SHEET_PURPLE = "#7b1fa2"; // 구글 시트에서 고친 칸(12/12 양방향, LSY (가): 프로그램 화면만 보라 테두리)
const editOutline = (level: EditLevel): CSSProperties =>
  level === "error"
    ? { outline: `2px solid ${EDIT_RED}`, outlineOffset: -2 }
    : level === "note"
      ? { outline: `1px dashed ${EDIT_RED}`, outlineOffset: -2 }
      : { outline: `2px solid ${EDIT_GREEN}`, outlineOffset: -2 };
const EditCorner = () => (
  <span
    aria-hidden
    style={{ position: "absolute", top: 0, right: 0, width: 0, height: 0, borderTop: `9px solid ${EDIT_RED}`, borderLeft: "9px solid transparent" }}
  />
);
const STOP_MARK = "⛔";
const BL_COL = "B/L Number";
const GROUP_KEY = "__group";
const DIFF_KEY = "__diff";
const GROUP_W = "var(--gw, 168px)"; // ⋮⋮ 손잡이 자리(12/09) 만큼 넓힘
const DIFF_W = "var(--dw, 110px)";
const diffCell = (bg: string) =>
  ({
    position: "sticky",
    left: 0,
    zIndex: 3, // 뒤 칸이 비쳐 지나가지 않게 + 너비를 선 포함으로 맞춤(separate 표, 12/05 LSY)
    boxSizing: "border-box",
    background: bg,
    width: DIFF_W,
    minWidth: DIFF_W,
    maxWidth: DIFF_W,
    }) as const;
const tdBase = {
  padding: "4px 8px",
  borderBottom: `1px solid ${ROW_LINE}`, // 가로줄 진하게(12/08 기업 피드백)
  borderRight: `1px solid ${COL_LINE}`, // 세로 구분선(엑셀 격자, 12/08 진하게)
  userSelect: "none" as const, // 끌어서 칸 고를 때 브라우저 글자 선택(회색 칠) 막음 — 복사는 Ctrl+C(칸 단위), 12/08 LSY
  fontSize: font.sm,
  whiteSpace: "nowrap", // 한 행 = 한 줄 높이(12/11 LSY). 칸 안 '\n'(세트 실적접수번호)도 한 줄로 이어 씀
  maxWidth: 260,
  overflow: "hidden",
  textOverflow: "ellipsis",
  outline: "none",
} as const;

type Pos = { r: number; c: number };

const NOTE_COL = "비고"; // 마우스 올림 글자만 ⚠️마다 줄바꿈(칸은 한 줄)
const WIDTH_KEY = "lsy.finalEdit.colWidths";
type Line = { row: HistoryRow; group: string; newGroup: boolean; vals: string[]; declId: string; declRows: string[]; matColor?: string; diff?: string; diffShort?: string };

function toValue(column: string, text: string): CellValue {
  const t = text.trim();
  if (NUM.has(column)) {
    const n = Number(t.replace(/,/g, ""));
    if (t && Number.isFinite(n)) return n;
  }
  return t;
}

const noop = () => undefined;
const locked = (row: HistoryRow) => row.status === "승인";
const editable = (row: HistoryRow, columns: string[], c: number) => c > 0 && !locked(row) && !COMPUTED.has(columns[c - 1]);

type RowProps = {
  shipperId: string;
  line: Line;
  r: number;
  columns: string[];
  selFrom: number; // 이 줄에서 고른 칸 범위(없으면 -1)
  selTo: number;
  selTop: boolean; // 고른 범위의 맨 위·맨 아래 줄(바깥 테두리, 12/09)
  selBottom: boolean;
  curC: number; // 이 줄의 지금 칸(없으면 -1) — Tab으로 들어올 칸
  firstRow: boolean;
  editC: number;
  editText: string;
  onEditText: (t: string) => void;
  onSave: (move?: boolean | "right" | "left") => void;
  onCancel: () => void;
  onDown: (r: number, c: number, shift: boolean) => void;
  onStart: (r: number, c: number) => void;
  picked: boolean; // 품목사항으로 넘길 행(체크)
  pickable: boolean; // 처음 고른 행과 같은 신고건일 때만(12/03 회의)
  onPick: (line: Line) => void;
  req: RequiredColumns | null; // 칸 경고 2단계 기준(12/08 LSY)
  edits: Record<string, { level: EditLevel; reason: string }> | undefined; // 고친 칸 검사(12/09)
  grab: Grab; // ⋮⋮ 손잡이: 끌어 다른 신고건에 놓기·누르면 메뉴(12/09)
  dropHere: boolean; // 끄는 중 이 행의 신고건 위(놓을 곳 표시)
};

// 행 손잡이(⋮⋮, 12/09 LSY): 노션처럼 잡고 끌어 다른 신고건 행에 놓으면 그 신고건으로, 누르면 메뉴
export type Grab = {
  start: (line: Line, e: DragEvent<HTMLElement>) => void;
  over: (line: Line, e: DragEvent<HTMLElement>) => void;
  drop: (line: Line, e: DragEvent<HTMLElement>) => void;
  end: () => void;
  menu: (line: Line, el: HTMLElement) => void;
};

function diffTdOf(line: Line, lock: boolean) {
  return (
    <td key="diff" title={line.diff || undefined} style={{ ...tdBase, ...diffCell(lock ? colors.bgSubtle : colors.bg), color: colors.text }}>
      {line.diffShort ?? line.diff ?? ""}
    </td>
  );
}

const Row = memo(function Row({ shipperId, line, r, columns, selFrom, selTo, selTop, selBottom, curC, firstRow, editC, editText, onEditText, onSave, onCancel, onDown, onStart, picked, pickable, onPick, req, edits, grab, dropHere }: RowProps) {
  const lock = locked(line.row);
  // 확인할 칸 이름 — 가로로 넘기기 전에도 보이게 맨 앞(신고건 칸)에 ⚠ 표시(피드백 11월 '첫 열에 느낌표', 12/03)
  // 12/08 LSY: ⚠는 빨강(꼭 필요한 칸이 비었거나 서류끼리 다름) 칸만
  // 빨강 칸이 있으면 빨간 ⚠, 확인할(노랑) 칸만 있으면 노란 ⚠
  const reds = columns.filter((col) => cellLevel(line.row, col, req) === "red");
  const yellows = columns.filter((col) => cellLevel(line.row, col, req) === "yellow");
  const tip = F.rowIssues(reds, yellows);
  const warn = (reds.length > 0 || yellows.length > 0) && (
    <span title={tip} aria-label={tip} style={{ color: reds.length ? colors.mismatch : YELLOW_MARK, fontWeight: 700 }}>
      ⚠
    </span>
  );
  const box = (
    <input
      type="checkbox"
      checked={picked}
      disabled={!pickable}
      onChange={() => onPick(line)}
      aria-label={F.pickLabel(line.group)}
      title={pickable ? F.pickHint : F.pickOther}
      style={{ margin: 0, cursor: pickable ? "pointer" : "not-allowed" }}
    />
  );
  const handle = (
    <button
      type="button"
      draggable={!lock && !!line.declId}
      onDragStart={(e) => grab.start(line, e)}
      onDragEnd={grab.end}
      onClick={(e) => grab.menu(line, e.currentTarget)}
      disabled={lock || !line.declId}
      aria-label={JUDGE.grab.label}
      title={lock ? JUDGE.grab.locked : JUDGE.grab.hint}
      style={{ border: "none", background: "none", padding: 0, cursor: lock ? "not-allowed" : "grab", color: colors.muted, fontSize: font.sm, lineHeight: 1 }}
    >
      ⋮⋮
    </button>
  );
  return (
    <tr
      style={{ background: lock ? colors.bgSubtle : undefined, outline: dropHere ? `2px solid ${colors.primary}` : undefined }}
      onDragOver={(e) => grab.over(line, e)}
      onDrop={(e) => grab.drop(line, e)}
    >
      {line.vals.map((v, c) => {
        const field = c > 0 ? line.row.cells[columns[c - 1]] : undefined;
        const manual = field?.final_value != null;
        // 고친 칸 검사(12/09): 고친 칸 + 같은 신고건 검사에 걸린 칸(합계·같은 B/L). LSY 배경색은 그대로, 테두리만
        const ed = c > 0 ? edits?.[columns[c - 1]] : undefined;
        const fromSheet = manual && (field?.evidence ?? []).some((e) => e.source === "MANUAL" && e.ref === "sheet");
        // 값을 실제로 바꾼 칸만 '수정' 테두리(HS 12/11: 저장만 하고 값이 프로그램 값과 같으면 고친 칸이 아님)
        const changed = manual && String(field?.final_value ?? "").trim().toUpperCase() !== String(field?.ai_value ?? "").trim().toUpperCase();
        const edLevel: EditLevel | null = ed?.level ?? (changed && !fromSheet ? "ok" : null);
        const level = c > 0 && !manual ? cellLevel(line.row, columns[c - 1], req) : null;
        const check = level !== null;
        // 빨강·노랑 모두 칸 전체 칠함(12/08 LSY: 알약은 글자가 잘려 칸 색으로)
        const red = level === "red";
        const softBg = red ? colors.mismatchSoft : YELLOW_BG;
        const ink = red ? colors.mismatch : YELLOW_INK;
        const canEdit = editable(line.row, columns, c);
        const sel = c >= selFrom && c <= selTo;
        return (
          <td
            key={c}
            data-r={r}
            data-c={c}
            tabIndex={curC === c || (curC < 0 && firstRow && c === 0) ? 0 : -1}
            aria-selected={sel}
            onMouseDown={(e: MouseEvent<HTMLElement>) => {
              if ((e.target as HTMLElement).closest("input,button,a")) return;
              onDown(r, c, e.shiftKey);
            }}
            onDoubleClick={() => onStart(r, c)}
            // 검역이력은 엑셀처럼 한 줄(12/04 LSY). 마우스를 올리면 전체 — 비고는 ⚠️마다 줄을 나눠 보임
            title={c === 0 ? undefined : [columns[c - 1] === NOTE_COL ? String(v ?? "").replace(/\s*(?=⚠)/g, "\n").trim() : v, edLevel ? `${F.edit[edLevel]}${ed?.reason ? `: ${ed.reason}` : ""}` : "", fromSheet ? F.fromSheet : "", check ? (level === "red" ? F.levelRed : F.levelYellow) : "", check && field?.memo ? field.memo : ""].filter(Boolean).join(" · ")}
            style={{
              ...tdBase,
              // 신고건 경계 굵은 선: tr 대신 칸에 그림(선이 칸과 같이 움직이게, 12/05 LSY)
              borderTop: line.newGroup && r > 0 ? `2px solid ${GROUP_LINE}` : undefined,
              // 칸 너비: 머리글에서 끌어 바꾼 값(표의 CSS 변수 --w{c}, 12/04 LSY). 없으면 기본(최대 260)
              ...(c === 0
                ? { width: GROUP_W, minWidth: GROUP_W, maxWidth: GROUP_W, borderRight: `1px solid ${HEAD_LINE}` }
                : { width: `var(--w${c}, auto)`, maxWidth: `var(--w${c}, 260px)` }),
              ...stickyCol(c, check ? softBg : lock ? colors.bgSubtle : colors.bg),
              cursor: canEdit ? "cell" : "default",
              // 문제 칸(12/04): 빨간 굵은 글자로만 표시(LSY: 색·표시 중 하나만). 빈 칸은 '확인 필요'
              color: check ? ink : c === 0 ? colors.muted : colors.text, // 고칠 수 없는 칸도 진하게(12/04)
              fontWeight: check || edLevel === "error" || (c === 0 && line.newGroup) ? 700 : 400,
              ...(edLevel && curC !== c ? editOutline(edLevel) : fromSheet && curC !== c ? { outline: `2px solid ${SHEET_PURPLE}`, outlineOffset: -2 } : {}),
              ...(edLevel === "error" && c >= STICKY_LEFT.length ? { position: "relative" as const } : {}),
              // 끌어서 고른 범위는 엑셀처럼 연한 파랑으로 칠하고, 지금 칸만 테두리(12/08 LSY — 칸마다 테두리면 따로따로 골라진 것처럼 보였음)
              background: sel && curC !== c
                ? SEL_BG
                : check
                ? softBg
                : c < STICKY_LEFT.length
                  ? lock
                    ? colors.bgSubtle
                    : colors.bg
                  : columns[c - 1] === MATERIAL_COL
                    ? line.matColor // 원본 시트처럼 같은 재질 = 같은 색(12/01)
                    : undefined,
              // 고른 범위: 연한 파랑 + 바깥에만 진한 파란 선, 지금 칸은 굵은 테두리(구글 시트처럼, 12/09 LSY)
              boxShadow: [
                curC === c ? `inset 0 0 0 2px ${colors.primary}` : "",
                sel && selTop ? `inset 0 1px 0 ${SEL_EDGE}` : "",
                sel && selBottom ? `inset 0 -1px 0 ${SEL_EDGE}` : "",
                sel && c === selFrom ? `inset 1px 0 0 ${SEL_EDGE}` : "",
                sel && c === selTo ? `inset -1px 0 0 ${SEL_EDGE}` : "",
              ].filter(Boolean).join(", ") || "none",
              }}
          >
            {editC === c ? (
              <input
                autoFocus
                value={editText}
                aria-label={F.editLabel(columns[c - 1])}
                onChange={(e) => onEditText(e.target.value)}
                onKeyDown={(e) => {
                  e.stopPropagation(); // 표의 이동 키와 섞이지 않게
                  if (e.key === "Enter") {
                    e.preventDefault();
                    onSave(true); // 엑셀처럼 저장하고 아래 칸으로
                  } else if (e.key === "Tab") {
                    e.preventDefault();
                    onSave(e.shiftKey ? "left" : "right"); // 엑셀처럼 저장하고 옆 칸으로(12/02 피드백)
                  } else if (e.key === "Escape") {
                    onCancel();
                  }
                }}
                onBlur={() => onSave()}
                style={{ width: "100%", minWidth: 120, font: "inherit", padding: 2 }}
              />
            ) : c === 0 ? (
              // 칸 자리 고정(12/03 '밤티' 피드백): [체크][신고건 N][⚠][⬇] — 같은 신고건 아래 행은 이름·⬇ 자리만 비움
              <span style={{ display: "grid", gridTemplateColumns: "14px 16px 62px 16px 26px", alignItems: "center", gap: 4 }}>
                {handle}
                {box}
                <span style={{ whiteSpace: "nowrap" }}>
                  {line.newGroup ? v : ""}
                  {/* 세트 나눔 짝 행(12/09): 연결선 = 위 행과 한 세트 */}
                  {line.row.parent_row_id && (
<SetConnector />
                  )}
                </span>
                <span title={warn ? tip : undefined} style={{ textAlign: "center", display: "block", padding: "6px 0", margin: "-6px 0" }}>{warn}</span>
                <span>
                  {line.newGroup && line.declId ? (
                    <ItemSheetButton shipperId={shipperId} selectedRowIds={line.declRows} declarationId={line.declId} onCreated={noop} lazy compact />
                  ) : null}
                </span>
              </span>
            ) : check ? (
              <span>{String(v ?? "").trim() ? v : F.checkEmpty}</span>
            ) : edLevel === "error" ? (
              <>
                {v} <span style={{ color: EDIT_RED }}>{STOP_MARK}</span>
                <EditCorner />
              </>
            ) : (
              v
            )}
          </td>
        );
      }).flatMap((td, c) => (c === 0 ? [diffTdOf(line, lock), td] : [td]))}
    </tr>
  );
});

export function FinalEditTable({
  shipperId,
  rows,
  decls,
  columns,
  onGroupsChanged,
}: {
  shipperId: string;
  rows: HistoryRow[];
  decls: Declaration[];
  columns: string[];
  onGroupsChanged?: () => void; // 신고건 합치기·나누기 뒤 행·신고건 다시 읽기(12/08)
}) {
  const [data, setData] = useState<HistoryRow[]>(rows);
  const req = useRequiredColumns();
  const reqRef = useRef(req);
  reqRef.current = req;
  // 기본은 승인 안 된 행 전체(최종 확인은 전부 봐야 해서 '확인할 것만'은 끔)
  const [filter, setFilter] = useState<RowFilterState>(emptyFilter("active"));
  const [cur, setCur] = useState<Pos | null>(null);
  const [anchor, setAnchor] = useState<Pos | null>(null);
  const [editing, setEditing] = useState<{ r: number; c: number; text: string } | null>(null);
  const [copied, setCopied] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [sync, setSync] = useState<{ state: "idle" | "waiting" | "busy"; out: HistorySheetOut | null }>({ state: "idle", out: null });
  const tableRef = useRef<HTMLTableElement | null>(null);
  const keyMove = useRef(false);
  // 칸 너비(12/04 LSY): 칸 이름 → px. 이 PC 브라우저에만 기억(없어도 기본 너비로 그림)
  const [widths, setWidths] = useState<Record<string, number>>({});
  useEffect(() => {
    try {
      setWidths(JSON.parse(localStorage.getItem(WIDTH_KEY) ?? "{}") as Record<string, number>);
    } catch {
      /* 기억한 너비가 없으면 기본 */
    }
  }, []);
  const setWidth = useCallback((col: string, w: number | undefined) => {
    setWidths((old) => {
      const next = { ...old };
      if (w === undefined) delete next[col];
      else next[col] = w;
      try {
        localStorage.setItem(WIDTH_KEY, JSON.stringify(next));
      } catch {
        /* 저장 못 해도 화면은 그대로 */
      }
      return next;
    });
  }, []);
  const startResize = (e: MouseEvent<HTMLElement>, col: string) => {
    e.preventDefault();
    e.stopPropagation();
    const th0 = (e.currentTarget.parentElement as HTMLElement | null)?.offsetWidth ?? 120;
    const x0 = e.clientX;
    const move = (ev: globalThis.MouseEvent) => setWidth(col, Math.max(40, Math.round(th0 + ev.clientX - x0)));
    const up = () => {
      window.removeEventListener("mousemove", move);
      window.removeEventListener("mouseup", up);
    };
    window.addEventListener("mousemove", move);
    window.addEventListener("mouseup", up);
  };
  const resizer = (key: string) => (
    <span
      role="separator"
      aria-orientation="vertical"
      title={F.resizeCol}
      onMouseDown={(e) => startResize(e, key)}
      onDoubleClick={(e) => {
        e.stopPropagation();
        setWidth(key, undefined);
      }}
      style={{ position: "absolute", top: 0, right: 0, width: 7, height: "100%", cursor: "col-resize", zIndex: 6 }}
    />
  );
  const colVars = useMemo(() => {
    const out: Record<string, string> = {};
    columns.forEach((c, j) => {
      if (widths[c]) out[`--w${j + 1}`] = `${widths[c]}px`;
    });
    if (widths[GROUP_KEY]) out["--gw"] = `${widths[GROUP_KEY]}px`;
    if (widths[DIFF_KEY]) out["--dw"] = `${widths[DIFF_KEY]}px`;
    return out;
  }, [columns, widths]);

  useEffect(() => setData(rows), [rows]);
  // 고친 칸 검사(HS 요청 12/09): 값이 바뀔 때마다 잠깐 뒤 다시 받기(실패하면 표시만 빠짐)
  const [editChecks, setEditChecks] = useState<EditChecks>({});
  useEffect(() => {
    if (!shipperId) return;
    let alive = true;
    const t = window.setTimeout(() => {
      getEditChecks(shipperId)
        .then((got) => alive && setEditChecks(got))
        .catch(() => alive && setEditChecks({}));
    }, 300);
    return () => {
      alive = false;
      window.clearTimeout(t);
    };
  }, [shipperId, data]);

  // 구분 칸(12/04 LSY): 화주 하나에 칸 1개로 통일 — 여러 행 신고건에서 값이 가장 자주 갈리는 칸(예: A사 모델, B사 영문 제품명)
  // 12/07: 화주 설정(folder_search_basis)이 있으면 그 칸으로 고정 — PC마다 달라지지 않게
  const [basisCol, setBasisCol] = useState<string | null>(null);
  useEffect(() => {
    let live = true;
    setBasisCol(null);
    getShipper(shipperId)
      // 기업 설정 '표의 구분 칸'(history_diff_column, JUJ 12/07)이 먼저, 비면 자료 폴더 검색 기준으로
      .then((d) => {
        if (!live) return;
        const chosen = d.settings.history_diff_column;
        setBasisCol(typeof chosen === "string" && chosen ? chosen : fixedDiffColumn(d.settings.folder_search_basis));
      })
      .catch(() => undefined); // 못 읽으면 자동
    return () => {
      live = false;
    };
  }, [shipperId]);
  const diffCol = useMemo(() => {
    if (basisCol) return basisCol;
    const byId = new Map(data.map((r) => [r.row_id, r]));
    return shipperDiffColumn(decls.map((d) => d.row_ids.map((id) => byId.get(id)).filter((r): r is HistoryRow => !!r)), columns);
  }, [basisCol, data, decls, columns]);
  // 신고건 순서대로, 신고건 밖 행은 맨 뒤. 칸 글자는 행이 바뀔 때만 다시 만든다
  const all = useMemo(() => {
    const byId = new Map(data.map((r) => [r.row_id, r]));
    const out: { row: HistoryRow; group: string; declId: string; declRows: string[]; diff?: string; diffShort?: string }[] = [];
    const used = new Set<string>();
    decls.forEach((d, i) => {
      d.row_ids.forEach((id) => {
        const r = byId.get(id);
        if (r && !used.has(id)) {
          out.push({ row: r, group: F.group(i + 1), declId: d.declaration_id, declRows: d.row_ids, diff: diffValue(r, diffCol) });
          used.add(id);
        }
      });
    });
    data.filter((r) => !used.has(r.row_id)).forEach((r) => out.push({ row: r, group: F.noGroup, declId: "", declRows: [], diff: diffValue(r, diffCol) }));
    // 구분 칸은 좁아서 앞부분이 같으면(예: 'STONEWARE (…') 다 똑같아 보임 → 같은 신고건 안에서 공통 앞부분을 빼고 다른 부분만 보임(12/08 LSY). 전체는 마우스를 올리면
    // 12/09 LSY: 신고건 안만 보면 1행 신고건·다른 신고건은 그대로 잘려 보임 → 화주 표 전체 행끼리 비교
    for (const ls of [out]) {
      const vals = ls.map((l) => l.diff ?? "").filter(Boolean);
      if (vals.length < 2 || new Set(vals).size < 2) continue;
      // 행마다: 다른 행과 가장 길게 같은 앞부분을 뺀다(12/09 LSY: SET 행 하나만 달라도 전부 'STONEWARE (…'로 보이던 것)
      const common = (x: string, y: string) => {
        let n = 0;
        while (n < x.length && n < y.length && x[n] === y[n]) n += 1;
        return n;
      };
      ls.forEach((l) => {
        const v = l.diff ?? "";
        if (!v) return;
        const n = Math.max(0, ...vals.filter((o) => o !== v).map((o) => common(v, o)));
        const cut = v.slice(0, n).search(/[\s(,/-][^\s(,/-]*$/); // 단어 경계까지만 자름
        const k = cut > 0 ? cut + 1 : 0;
        if (k >= 4) l.diffShort = `…${v.slice(k)}`;
      });
    }
    return out;
  }, [data, decls, diffCol]);

  // 칸 글자 기억: 칸 목록이 바뀌면 새로(행이 칸 목록보다 먼저 와서 첫 칸만 보이던 문제, 12/01)
  const cache = useRef(new WeakMap<HistoryRow, { cols: string[]; vals: string[] }>());
  const matColors = useMemo(() => materialColorMap(all.map((l) => String(shown(l.row.cells[MATERIAL_COL]) ?? ""))), [all]);
  const lines: Line[] = useMemo(() => {
    const shownRows = all.filter((l) => passes(l.row, filter, l.group));
    return shownRows.map((l, i) => {
      const hit = cache.current.get(l.row);
      let vals = hit && hit.cols === columns ? hit.vals : undefined;
      if (!vals) {
        vals = [l.group, ...columns.map((c) => fmtCell(c, shown(l.row.cells[c])))];
        cache.current.set(l.row, { cols: columns, vals });
      }
      const matColor = matColors.get(String(shown(l.row.cells[MATERIAL_COL]) ?? "").trim());
      return { ...l, vals, matColor, newGroup: i === 0 || shownRows[i - 1].group !== l.group };
    });
  }, [all, filter, columns, matColors]);
  const nRows = lines.length;
  const nCols = columns.length + 1;

  // 거르기를 바꾸면 고른 칸을 처음으로
  useEffect(() => {
    setCur(null);
    setAnchor(null);
    setEditing(null);
  }, [filter]);

  // 키보드로 옮긴 칸에 초점
  useEffect(() => {
    if (!cur || !keyMove.current) return;
    keyMove.current = false;
    const el = tableRef.current?.querySelector<HTMLElement>(`:scope > tbody > tr > td[data-r="${cur.r}"][data-c="${cur.c}"]`);
    el?.focus({ preventScroll: true });
    keepInView(el);
  }, [cur]);

  const a = anchor ?? cur;
  const range = cur && a ? { r1: Math.min(a.r, cur.r), r2: Math.max(a.r, cur.r), c1: Math.min(a.c, cur.c), c2: Math.max(a.c, cur.c) } : null;

  const linesRef = useRef(lines);
  useEffect(() => {
    linesRef.current = lines;
  }, [lines]);
  // 되돌리기(Ctrl+Z): 고치기 한 번(입력·붙여넣기·지우기)마다 고치기 전 확정 값을 쌓아 둔다
  // 신고건 합치기·빼기·초기화는 하기 전 묶음(행마다 손 묶음 id)을 쌓는다(12/08 LSY, 묶음 되돌리기)
  const undoRef = useRef<({ rowId: string; column: string; prev: CellValue | null }[] | { group: Record<string, string | null> })[]>([]);
  const remember = (batch: { row: HistoryRow; column: string }[]) => {
    if (!batch.length) return;
    undoRef.current.push(batch.map((b) => ({ rowId: b.row.row_id, column: b.column, prev: (b.row.cells[b.column]?.final_value ?? null) as CellValue | null })));
    if (undoRef.current.length > 50) undoRef.current.shift();
  };
  const dragRef = useRef(false);
  useEffect(() => {
    const up = () => {
      dragRef.current = false;
      headDragRef.current = false;
    };
    window.addEventListener("mouseup", up);
    return () => window.removeEventListener("mouseup", up);
  }, []);
  // 머리글 누르면 그 열 전체 선택 + 복사 때 머리글도 같이(엑셀처럼, 12/08 LSY). Shift+누르기 = 열 범위 넓히기
  const [withHead, setWithHead] = useState(false);
  const headDragRef = useRef(false);
  // 끄는 중 표 끝에 가면 표가 따라 움직이며 선택이 늘어남(12/09 LSY)
  useDragAutoScroll(
    tableRef,
    () => !editing && (dragRef.current || headDragRef.current),
    (r, c) => setCur((p) => {
      const n = headDragRef.current ? { r: nRows - 1, c } : { r, c };
      return p && p.r === n.r && p.c === n.c ? p : n;
    }),
  );
  const dragCol = (c: number) => {
    if (headDragRef.current && nRows) setCur({ r: nRows - 1, c });
  };
  const pickCol = (c: number, shift: boolean) => {
    if (!nRows) return;
    headDragRef.current = true; // 머리글 끌어 여러 열 고르기(12/09)
    if (!shift || !withHead) setAnchor({ r: 0, c });
    setCur({ r: nRows - 1, c });
    setWithHead(true);
  };
  const onDown = useCallback((r: number, c: number, shift: boolean) => {
    dragRef.current = true;
    setWithHead(false);
    setCur({ r, c });
    if (!shift) setAnchor({ r, c });
  }, []);
  const onStart = useCallback(
    (r: number, c: number, text?: string) => {
      const line = linesRef.current[r];
      if (!line || !editable(line.row, columns, c)) return;
      setEditing({ r, c, text: text ?? String(shown(line.row.cells[columns[c - 1]]) ?? "") });
    },
    [columns],
  );

  // 시트 반영은 공용 예약(historySync): 탭을 옮겨도 예약이 취소되지 않고, 탭 4에서 고른 값도 같은 방식으로 반영(12/01)
  const schedule = useCallback(() => scheduleHistorySync(shipperId), [shipperId]);
  useEffect(
    () =>
      onHistorySync((sid, s) => {
        if (sid === shipperId) setSync((old) => ({ state: s.state, out: s.out ?? (s.state === "idle" ? null : old.out) }));
      }),
    [shipperId],
  );

  // 시트 체크박스(A1)로 품목사항을 만들었으면 알려 준다(12/04 LSY). 체크가 풀린 시트를 다시 반영하도록 예약도 한다.
  const [sheetMade, setSheetMade] = useState("");
  useEffect(
    () =>
      watchSheetChecks(shipperId, (out) => {
        setSheetMade(F.sheetMade(out.made ?? 0, (out.failed ?? []).join(" / ")));
        scheduleHistorySync(shipperId);
      }),
    [shipperId],
  );

  const editRef = useRef(editing);
  useEffect(() => {
    editRef.current = editing;
  }, [editing]);
  const onSave = useCallback(async (move?: boolean | "right" | "left") => {
    const ed = editRef.current;
    if (!ed) return;
    editRef.current = null; // Enter 뒤 blur로 두 번 저장하지 않게
    setEditing(null);
    if (move) {
      const nc = columns.length; // 0번 = 신고건 칸, 1..nc = 값 칸
      const next =
        move === true
          ? { r: Math.min(linesRef.current.length - 1, ed.r + 1), c: ed.c }
          : { r: ed.r, c: Math.max(0, Math.min(nc, ed.c + (move === "right" ? 1 : -1))) };
      keyMove.current = true;
      setCur(next);
      setAnchor(next);
    } else {
      keyMove.current = true; // 저장 뒤 표로 초점을 돌려 방향키가 바로 먹게
      setCur({ r: ed.r, c: ed.c });
    }
    const line = linesRef.current[ed.r];
    if (!line) return;
    const column = columns[ed.c - 1];
    const before = String(shown(line.row.cells[column]) ?? "");
    // 12/08 LSY: 노란 칸(확인 필요)에서 값을 안 바꾸고 Enter = 이 값이 맞다고 '확인' → 확정 값으로 저장해 노랑을 끈다.
    // 빨강(꼭 필요한데 없음·서류끼리 다름)은 확인으로 끄지 않는다 — 자료를 채우거나 값을 고르면 꺼진다
    const confirm =
      ed.text.trim() === before.trim() && !!before.trim() && line.row.cells[column]?.final_value == null && cellLevel(line.row, column, reqRef.current) === "yellow";
    if (ed.text.trim() === before.trim() && !confirm) return;
    setError(null);
    try {
      const body =
        ed.text.trim() === "" && line.row.cells[column]?.final_value != null ? { column, clear: true } : { column, value: toValue(column, ed.text) };
      remember([{ row: line.row, column }]);
      const updated = await patchCell(line.row.row_id, body);
      setData((d) => d.map((x) => (x.row_id === updated.row_id ? updated : x)));
      schedule();
      if (column === BL_COL) await askIfMoved(line);
    } catch (e) {
      setError(e);
    }
  }, [columns, schedule]); // eslint-disable-line react-hooks/exhaustive-deps -- askIfMoved는 매번 새로 만들어도 동작이 같음
  // B/L을 바꿔 행이 다른 신고건으로 옮겨 가면 확인 창(HS 지시 12/09). 취소 = B/L 수정 되돌리기
  async function askIfMoved(line: Line) {
    const id = line.row.row_id;
    const prev = (line.row.cells[BL_COL]?.final_value ?? null) as CellValue | null;
    const now = await getDeclarations(shipperId);
    const idx = now.findIndex((d) => d.row_ids.includes(id));
    const before = new Set(line.declRows.filter((x) => x !== id));
    const after = new Set(idx >= 0 ? now[idx].row_ids.filter((x) => x !== id) : []);
    const same = before.size === after.size && [...before].every((x) => after.has(x));
    if (same) return;
    const to = idx >= 0 ? F.group(idx + 1) : F.edit.newGroup;
    if (window.confirm(F.edit.moved(line.group, to))) {
      onGroupsChanged?.();
      return;
    }
    const back = await patchCell(id, prev == null ? { column: BL_COL, clear: true } : { column: BL_COL, value: prev });
    setData((d) => d.map((x) => (x.row_id === back.row_id ? back : x)));
    schedule();
  }
  const onCancel = useCallback(() => {
    editRef.current = null;
    setEditing(null);
  }, []);
  const onEditText = useCallback((text: string) => setEditing((e) => (e ? { ...e, text } : e)), []);

  const go = (p: Pos, extend: boolean) => {
    const next = { r: Math.max(0, Math.min(nRows - 1, p.r)), c: Math.max(0, Math.min(nCols - 1, p.c)) };
    keyMove.current = true;
    setCur(next);
    if (!extend) setAnchor(next);
  };

  // 엑셀에서 복사한 칸(탭·줄바꿈)을 고른 칸부터 붙여 넣기(12/01). 고칠 수 없는 칸(승인 행·계산 칸)은 건너뜀
  const [pasteNote, setPasteNote] = useState("");
  // 행 고르기: 품목사항으로 넘기기(한 신고건 안에서만, 12/03 회의) + 신고건 합치기·나누기(여러 신고건, 12/08 기업 피드백).
  // declId = 처음 고른 행의 신고건(합치기는 여기로 모은다), decls = 고른 행들의 신고건
  const router = useRouter();
  const [picked, setPicked] = useState<{ declId: string; ids: string[]; decls: Record<string, string> }>({ declId: "", ids: [], decls: {} });
  const clearPick = () => setPicked({ declId: "", ids: [], decls: {} });
  const onPick = useCallback((line: Line) => {
    setPicked((p) => {
      if (!line.declId) return p;
      const id = line.row.row_id;
      const decls = { ...p.decls };
      const ids = p.ids.includes(id) ? p.ids.filter((x) => x !== id) : [...p.ids, id];
      if (ids.includes(id)) decls[id] = line.declId;
      else delete decls[id];
      return { declId: ids.length ? decls[ids[0]] : "", ids, decls };
    });
  }, []);
  const pickedDecls = [...new Set(Object.values(picked.decls))];
  const oneDecl = pickedDecls.length === 1;
  const [groupBusy, setGroupBusy] = useState(false);
  const [groupNote, setGroupNote] = useState("");
  const [canUndoGroup, setCanUndoGroup] = useState(false);
  const snapGroups = () => Object.fromEntries(data.map((r) => [r.row_id, r.group_override ?? null]));
  // 묶음 되돌리기: 하기 전 손 묶음 그대로 다시 옮기고, 그때 자동이던 행은 자동으로. 옮길 신고건이 없어졌으면 새 신고건으로(같은 행끼리는 그대로 묶임)
  const restoreGroups = async (prev: Record<string, string | null>) => {
    // 바뀐 행만 보내고 서버가 한 번에 얹은 뒤 자동 묶기를 1번만 돈다(12/11: 신고건마다 따로 불러 느렸음)
    const diff = Object.fromEntries(
      Object.entries(prev).filter(([id, g]) => (data.find((r) => r.row_id === id)?.group_override ?? null) !== g),
    );
    await groupAct(async () => {
      if (Object.keys(diff).length) await restoreGroupsApi(shipperId, diff);
      return F.groupUndone;
    }, false);
  };
  const groupAct = async (fn: () => Promise<string>, record = true) => {
    const before = snapGroups();
    setGroupBusy(true);
    setError(null);
    try {
      setGroupNote(await fn());
      if (record) {
        undoRef.current.push({ group: before });
        if (undoRef.current.length > 50) undoRef.current.shift();
      }
      setCanUndoGroup(undoRef.current.some((u) => !Array.isArray(u)));
      clearPick();
      onGroupsChanged?.();
    } catch (e) {
      setError(e);
    } finally {
      setGroupBusy(false);
    }
  };
  const groupName = (did: string) => all.find((x) => x.declId === did)?.group ?? did;
  // ⋮⋮ 끌기·메뉴(12/09 LSY): 고른(체크) 행이 있고 그 행을 잡으면 고른 행 모두, 아니면 그 행만
  const dragIds = useRef<string[]>([]);
  const [dropDecl, setDropDecl] = useState<string>(""); // 놓을 신고건(declId) 또는 "new"
  const [dragging, setDragging] = useState(false);
  const [menu, setMenu] = useState<{ line: Line; x: number; y: number } | null>(null);
  const idsFor = (line: Line) => (picked.ids.includes(line.row.row_id) ? picked.ids : [line.row.row_id]).filter((id) => !locked(data.find((r) => r.row_id === id) ?? line.row));
  const moveIds = (ids: string[], target: string) => {
    if (!ids.length) return;
    void groupAct(async () => {
      await moveToGroup(shipperId, ids, target);
      return target === "new" ? F.split(ids.length) : F.merged(ids.length, groupName(target));
    });
  };
  const grabRef = useRef({ idsFor, moveIds });
  grabRef.current = { idsFor, moveIds };
  const grab: Grab = useMemo(
    () => ({
      start: (line, e) => {
        dragIds.current = grabRef.current.idsFor(line);
        e.dataTransfer.effectAllowed = "move";
        e.dataTransfer.setData("text/plain", dragIds.current.join(","));
        setMenu(null);
        setDragging(true);
      },
      over: (line, e) => {
        if (!dragIds.current.length || !line.declId) return;
        e.preventDefault();
        setDropDecl((d) => (d === line.declId ? d : line.declId));
      },
      drop: (line, e) => {
        e.preventDefault();
        const ids = dragIds.current.filter((id) => !line.declRows.includes(id));
        dragIds.current = [];
        setDropDecl("");
        setDragging(false);
        if (line.declId) grabRef.current.moveIds(ids, line.declId);
      },
      end: () => {
        dragIds.current = [];
        setDropDecl("");
        setDragging(false);
      },
      menu: (line, el) => {
        const b = el.getBoundingClientRect();
        setMenu({ line, x: b.left, y: b.bottom + 4 });
      },
    }),
    [],
  );
  const declOrder = useMemo(() => [...new Map(all.filter((l) => l.declId).map((l) => [l.declId, l.group])).entries()], [all]);
  const manualAll = data.filter((r) => r.group_override).map((r) => r.row_id);
  const resetAll = () => {
    if (!window.confirm(F.resetConfirm(manualAll.length))) return;
    void groupAct(async () => F.undone((await undoGroups(shipperId, { rowIds: manualAll })).rows));
  };
  // 버튼 옆 [되돌리기]: 표를 안 눌러도 바로 전 묶음 작업 1번 되돌림(Ctrl+Z와 같은 기록)
  const undoLastGroup = () => {
    const i = undoRef.current.map((u) => !Array.isArray(u)).lastIndexOf(true);
    if (i < 0) return;
    const [step] = undoRef.current.splice(i, 1);
    if (!Array.isArray(step)) void restoreGroups(step.group);
  };
  const goItems = () => {
    if (!picked.ids.length) return;
    // decls: 행마다 신고건(같은 순서). 여러 신고건이면 품목사항 화면이 신고건마다 표로 나눈다(12/08).
    // 열리면 신고건마다 구글 시트를 자동으로 만든다(12/04)
    const order = [...all].map((l) => l.row.row_id).filter((id) => picked.ids.includes(id));
    router.push(
      `/judge/items/?rows=${encodeURIComponent(order.join(","))}&decls=${encodeURIComponent(order.map((id) => picked.decls[id]).join(","))}`,
    );
  };
  const onPaste = async (e: ClipboardEvent<HTMLTableElement>) => {
    if (!cur || editing) return;
    const text = e.clipboardData.getData("text/plain");
    if (!text) return;
    e.preventDefault();
    const grid = text.replace(/\r/g, "").replace(/\n$/, "").split("\n").map((line) => line.split("\t"));
    const jobs: { row: HistoryRow; column: string; value: string }[] = [];
    let skipped = 0;
    grid.forEach((vals, dr) => {
      const line = lines[cur.r + dr];
      vals.forEach((v, dc) => {
        const c = cur.c + dc;
        if (!line || c >= nCols) return;
        if (!editable(line.row, columns, c)) {
          skipped += 1;
          return;
        }
        const column = columns[c - 1];
        if (String(shown(line.row.cells[column]) ?? "").trim() !== v.trim()) jobs.push({ row: line.row, column, value: v });
      });
    });
    if (!jobs.length) {
      setPasteNote(F.pasted(0, skipped));
      return;
    }
    setError(null);
    setPasteNote(F.pasting(jobs.length));
    let done = 0;
    remember(jobs);
    try {
      for (const j of jobs) {
        const body = j.value.trim() === "" && j.row.cells[j.column]?.final_value != null ? { column: j.column, clear: true } : { column: j.column, value: toValue(j.column, j.value) };
        const updated = await patchCell(j.row.row_id, body);
        setData((d) => d.map((x) => (x.row_id === updated.row_id ? updated : x)));
        done += 1;
      }
    } catch (err) {
      setError(err);
    }
    setPasteNote(F.pasted(done, skipped));
    if (done) schedule();
  };

  const copy = async () => {
    if (!range) return;
    // 신고 사이트 숫자 칸에 바로 붙도록 숫자의 천 단위 쉼표는 빼고 복사(화면 표시는 그대로, 12/02 기업 피드백)
    const plain = (v: string) => (/^-?\d{1,3}(,\d{3})+(\.\d+)?$/.test(v) ? v.replace(/,/g, "") : v);
    const head = withHead ? [[F.groupCol, ...columns].slice(range.c1, range.c2 + 1)] : [];
    const text = toTsv([...head, ...lines.slice(range.r1, range.r2 + 1).map((l) => l.vals.slice(range.c1, range.c2 + 1).map(plain))]);
    try {
      await navigator.clipboard.writeText(text);
    } catch {
      const ta = document.createElement("textarea");
      ta.value = text;
      document.body.appendChild(ta);
      ta.select();
      document.execCommand("copy");
      ta.remove();
    }
    setCopied(true);
    window.setTimeout(() => setCopied(false), 1200);
  };

  const runBatch = async (items: { rowId: string; column: string; body: Parameters<typeof patchCell>[1] }[]) => {
    setError(null);
    try {
      for (const it of items) {
        const updated = await patchCell(it.rowId, it.body);
        setData((d) => d.map((x) => (x.row_id === updated.row_id ? updated : x)));
      }
    } catch (err) {
      setError(err);
    }
    if (items.length) schedule();
  };
  // Delete·Backspace: 고른 범위에서 고칠 수 있는 칸의 확정 값을 지운다 → 프로그램 값(ai_value)으로 돌아감(빈 값 저장은 history PATCH가 받지 않음)
  const clearRange = () => {
    if (!range) return;
    const batch: { row: HistoryRow; column: string }[] = [];
    for (let r = range.r1; r <= range.r2; r++) {
      const line = lines[r];
      if (!line) continue;
      for (let c = Math.max(1, range.c1); c <= range.c2; c++) {
        if (!editable(line.row, columns, c)) continue;
        const column = columns[c - 1];
        if (String(shown(line.row.cells[column]) ?? "").trim() === "") continue;
        batch.push({ row: line.row, column });
      }
    }
    remember(batch);
    void runBatch(
      batch.map((b) => ({
        rowId: b.row.row_id,
        column: b.column,
        body: b.row.cells[b.column]?.final_value != null ? { column: b.column, clear: true } : { column: b.column, value: "" },
      })),
    );
  };
  const undo = () => {
    const last = undoRef.current.pop();
    if (!last) return;
    if (!Array.isArray(last)) {
      void restoreGroups(last.group);
      return;
    }
    void runBatch(
      [...last].reverse().map((u) => ({ rowId: u.rowId, column: u.column, body: u.prev == null ? { column: u.column, clear: true } : { column: u.column, value: u.prev } })),
    );
  };
  const onOver = (e: MouseEvent<HTMLTableElement>) => {
    if (!dragRef.current || e.buttons !== 1 || editing) return;
    const td = (e.target as HTMLElement).closest<HTMLElement>("td[data-r]");
    if (!td || td.closest("table") !== tableRef.current) return;
    const r = Number(td.dataset.r);
    const c = Number(td.dataset.c);
    if (cur && cur.r === r && cur.c === c) return;
    setCur({ r, c });
  };

  const onKeyDown = (e: KeyboardEvent<HTMLTableElement>) => {
    if (!cur || editing) return;
    const mod = e.ctrlKey || e.metaKey;
    if (mod && e.key.toLowerCase() === "z") {
      e.preventDefault();
      undo();
      return;
    }
    if (e.key === "Delete" || e.key === "Backspace") {
      e.preventDefault();
      clearRange();
      return;
    }
    if (mod && e.key.toLowerCase() === "c") {
      e.preventDefault();
      void copy();
      return;
    }
    if (mod && e.key.toLowerCase() === "a") {
      e.preventDefault();
      setAnchor({ r: 0, c: 0 });
      setCur({ r: nRows - 1, c: nCols - 1 });
      return;
    }
    if (e.key === "F2" || (e.key.length === 1 && !mod && !e.altKey)) {
      // 칸을 고른 상태에서 글자를 치면 바로 고치기 시작(엑셀처럼)
      e.preventDefault();
      onStart(cur.r, cur.c, e.key === "F2" ? undefined : e.key);
      return;
    }
    const moves: Record<string, Pos> = {
      ArrowUp: { r: cur.r - 1, c: cur.c },
      ArrowDown: { r: cur.r + 1, c: cur.c },
      ArrowLeft: { r: cur.r, c: cur.c - 1 },
      ArrowRight: { r: cur.r, c: cur.c + 1 },
    };
    if (moves[e.key]) {
      e.preventDefault();
      go(moves[e.key], e.shiftKey);
    } else if (e.key === "Tab") {
      const last = cur.r === nRows - 1 && cur.c === nCols - 1;
      const first = cur.r === 0 && cur.c === 0;
      if ((!e.shiftKey && last) || (e.shiftKey && first)) return;
      e.preventDefault();
      let { r, c } = cur;
      c += e.shiftKey ? -1 : 1;
      if (c >= nCols) [r, c] = [r + 1, 0];
      if (c < 0) [r, c] = [r - 1, nCols - 1];
      go({ r, c }, false);
    } else if (e.key === "Enter") {
      e.preventDefault();
      go({ r: cur.r + (e.shiftKey ? -1 : 1), c: cur.c }, false);
    } else if (e.key === "Escape") {
      setAnchor(cur);
    }
  };

  // 고치기 전에도 시트 링크를 띄운다(12/11 LSY)
  // + 시트 최종 수정 시각(사람이 시트에서 고쳐도 바뀜): 반영이 끝날 때마다·1분마다 다시 읽는다
  const [sheetUrl, setSheetUrl] = useState("");
  const [sheetModified, setSheetModified] = useState("");
  useEffect(() => {
    let live = true;
    const read = () =>
      getHistorySheetLink(shipperId)
        .then((o) => {
          if (!live) return;
          setSheetUrl(o.url);
          setSheetModified(o.modified ?? "");
        })
        .catch(() => undefined);
    void read();
    const t = window.setInterval(read, 60000);
    return () => {
      live = false;
      window.clearInterval(t);
    };
  }, [shipperId, sync.out]);
  const linkUrl = (sync.out?.ok && sync.out.url) || sheetUrl;

  const status = (() => {
    if (sync.state === "waiting") return { text: F.waiting, color: colors.muted };
    if (sync.state === "busy") return { text: F.syncing, color: colors.muted };
    if (!sync.out) return { text: F.notYet, color: colors.muted };
    if (sync.out.ok && sync.out.unchanged) return { text: F.unchanged(sync.out.title ?? ""), color: colors.muted };
    if (sync.out.ok) return { text: F.synced(sync.out.title ?? "", sync.out.at ?? ""), color: colors.ok };
    return { text: F.syncFail(sync.out.reason ?? ""), color: colors.needCheck };
  })();

  return (
    <div style={{ display: "grid", gap: space.xs }}>
      <div style={{ fontSize: font.sm, color: status.color }} aria-live="polite">
        {status.text}{" "}
        {linkUrl && (
          <a href={linkUrl} target="_blank" rel="noreferrer">
            {F.open}
          </a>
        )}
      </div>
      {sheetMade && (
        <div style={{ fontSize: font.sm, color: colors.muted }} aria-live="polite">
          {sheetMade}
        </div>
      )}
      {error !== null && <ErrorLine error={error} />}
      <div style={{ display: "flex", gap: space.sm, alignItems: "center", flexWrap: "wrap" }}>
        <Button small variant="primary" disabled={!picked.ids.length || groupBusy} onClick={goItems} title={oneDecl ? undefined : F.itemsOneDecl}>
          {F.toItems(picked.ids.length)}
        </Button>
        <span style={{ color: colors.border }}>|</span>
        <Button small disabled={!canUndoGroup || groupBusy} onClick={undoLastGroup} title={F.undoHint}>
          {F.undo}
        </Button>
        <Button small disabled={!manualAll.length || groupBusy} onClick={resetAll} title={F.resetHint}>
          {F.reset}
        </Button>
        {picked.ids.length > 0 && (
          <Button small onClick={clearPick}>
            {F.pickClear}
          </Button>
        )}
        <span style={{ fontSize: font.sm, color: colors.muted }}>
          {picked.ids.length ? (oneDecl ? F.pickedIn(groupName(picked.declId)) : F.pickedMany(pickedDecls.length, picked.ids.length)) : F.pickHint}
        </span>
      </div>
      {groupNote && (
        <div style={{ fontSize: font.sm, color: colors.muted }} aria-live="polite">
          {groupNote}
        </div>
      )}
      <RowFilter value={filter} onChange={setFilter} columns={columns} shown={nRows} total={all.length} unit="행" />
      {nRows === 0 && <div style={{ fontSize: font.sm, color: colors.muted }}>{JUDGE.rowFilter.none}</div>}
      <div style={{ overflow: "auto", maxHeight: "70vh" }}>
        <table
          ref={tableRef}
          onKeyDown={onKeyDown}
          onMouseOver={onOver}
          onPaste={(e) => void onPaste(e)}
          // separate: collapse면 고정 칸·너비 끌기 때 세로선이 제자리에 남음 → 칸마다 선을 그려 같이 움직이게(12/05 LSY)
          style={{ borderCollapse: "separate", borderSpacing: 0, minWidth: "100%", ...colVars } as CSSProperties}
          aria-label={F.label}
        >
          <thead>
            <tr>
              <th title={diffCol ? F.diffHead(diffCol) : F.diffTitle} style={{ ...th, ...diffCell(th.background), zIndex: 5, overflow: "hidden", textOverflow: "ellipsis" }}>
                {F.diffCol}
                {diffCol && <span style={{ color: colors.muted, fontWeight: 400 }}> {diffCol.split(" (")[0].split("(")[0]}</span>}
                {resizer(DIFF_KEY)}
              </th>
              <th onMouseDown={(e) => pickCol(0, e.shiftKey)} onMouseEnter={() => dragCol(0)} style={{ ...th, cursor: "pointer", ...stickyCol(0, th.background), borderRight: `1px solid ${HEAD_LINE}`, width: GROUP_W, minWidth: GROUP_W, maxWidth: GROUP_W, zIndex: 5 /* 옆으로 넘길 때 다른 머리글이 위로 지나가지 않게(12/04) */ }}>
                {F.groupCol}
                {resizer(GROUP_KEY)}
              </th>
              {columns.map((c, j) => (
                <th
                  key={c}
                  onMouseDown={(e) => {
                    if ((e.target as HTMLElement).getAttribute("role") !== "separator") pickCol(j + 1, e.shiftKey);
                  }}
                  onMouseEnter={() => dragCol(j + 1)}
                  style={{
                    ...th,
                    cursor: "pointer",
                    ...(j === 0 ? stickyCol(1, th.background) : {}),
                    color: COMPUTED.has(c) ? colors.muted : colors.text,
                    width: widths[c],
                    maxWidth: widths[c],
                    ...(widths[c] ? { overflow: "hidden", textOverflow: "ellipsis" } : {}),
                  }}
                  title={c}
                >
                  {c.split(" (")[0]}
                  {/* 엑셀처럼 머리글 오른쪽 끝을 끌어 칸 너비 바꾸기, 두 번 누르면 원래대로(12/04 LSY) */}
                  <span
                    role="separator"
                    aria-orientation="vertical"
                    title={F.resizeCol}
                    onMouseDown={(e) => startResize(e, c)}
                    onDoubleClick={() => setWidth(c, undefined)}
                    style={{ position: "absolute", top: 0, right: 0, width: 7, height: "100%", cursor: "col-resize", zIndex: 4 }}
                  />
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {lines.map((l, r) => {
              const inSel = !!range && r >= range.r1 && r <= range.r2;
              return (
                <Row
                  key={l.row.row_id}
                  shipperId={shipperId}
                  line={l}
                  r={r}
                  columns={columns}
                  req={req}
                  edits={editChecks[l.row.row_id]}
                  selFrom={inSel && range ? range.c1 : -1}
                  selTo={inSel && range ? range.c2 : -2}
                  selTop={!!range && r === range.r1}
                  selBottom={!!range && r === range.r2}
                  curC={cur?.r === r ? cur.c : -1}
                  firstRow={r === 0 && !cur}
                  editC={editing?.r === r ? editing.c : -1}
                  editText={editing?.r === r ? editing.text : ""}
                  onEditText={onEditText}
                  onSave={onSave}
                  onCancel={onCancel}
                  onDown={onDown}
                  onStart={onStart}
                  picked={picked.ids.includes(l.row.row_id)}
                  pickable={!!l.declId}
                  onPick={onPick}
                  grab={grab}
                  dropHere={!!dropDecl && dropDecl === l.declId && !dragIds.current.every((id) => l.declRows.includes(id))}
                />
              );
            })}
          </tbody>
        </table>
      </div>
      {/* 끄는 중에만: 여기 놓으면 새 신고건(예전 [따로 신고]) */}
      {dragging ? (
        <div
          onDragOver={(e) => {
            if (!dragIds.current.length) return;
            e.preventDefault();
            setDropDecl("new");
          }}
          onDrop={(e) => {
            e.preventDefault();
            const ids = dragIds.current;
            dragIds.current = [];
            setDropDecl("");
            setDragging(false);
            moveIds(ids, "new");
          }}
          style={{ border: `2px dashed ${dropDecl === "new" ? colors.primary : colors.border}`, borderRadius: 6, padding: space.sm, textAlign: "center", color: colors.primary, fontSize: font.sm }}
        >
          {JUDGE.grab.newDrop}
        </div>
      ) : null}
      {menu && (
        <GrabMenu
          x={menu.x}
          y={menu.y}
          line={menu.line}
          count={idsFor(menu.line).length}
          groups={declOrder.filter(([id]) => id !== menu.line.declId)}
          picked={picked.ids.includes(menu.line.row.row_id)}
          manual={!!menu.line.row.group_override}
          onMove={(target) => moveIds(idsFor(menu.line), target)}
          onPick={() => onPick(menu.line)}
          onAuto={() => void groupAct(async () => F.undone((await undoGroups(shipperId, { rowIds: idsFor(menu.line) })).rows))}
          onClose={() => setMenu(null)}
        />
      )}
      <div style={{ fontSize: font.sm, color: colors.muted, display: "flex", gap: space.sm, alignItems: "center" }}>
        <InfoTip lines={JUDGE.info.history} up />
        {sheetModified && <span style={{ fontSize: 11 }}>{F.sheetModified(sheetModified)}</span>}
        <span style={{ display: "inline-flex", gap: space.sm, alignItems: "center" }}>
          {F.edit.legend}
          {(["ok", "note", "error"] as const).map((lv) => (
            <span key={lv} style={{ ...editOutline(lv), position: "relative", padding: "1px 8px", color: lv === "ok" ? EDIT_GREEN : EDIT_RED, fontWeight: lv === "error" ? 700 : 400 }}>
              {F.edit[lv].split(" —")[0]}
              {lv === "error" && <> {STOP_MARK}<EditCorner /></>}
            </span>
          ))}
        </span>
        {copied ? JUDGE.page.gridCopied : pasteNote}
      </div>
    </div>
  );
}
