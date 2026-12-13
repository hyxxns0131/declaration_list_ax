"use client";
// 신고건 1개 안의 행 표(탭 4). 엑셀처럼 칸 고르기·Tab/Enter/방향키 이동·Ctrl+C 복사(피드백 11/30, useSheetGrid).
// 칸의 [근거·수정](또는 F2) → JudgeEvidence(후보 고르기만). 제품명 → 상세 패널. 행 고르기 체크박스는 버튼 줄이기로 뺌(12/01). 담당: LSY
import { Badge } from "@/components/ui/Badge";
import { colors, font, space } from "@/components/ui/tokens";
import { JUDGE_COLUMNS } from "@/components/judge/JudgeEvidence";
import { ColorCell } from "@/components/judge/ColorCell";
import { NoteCell } from "@/components/judge/NoteCell";
import { useSheetGrid } from "@/components/judge/useSheetGrid";
import {
  YELLOW_BG,
  YELLOW_INK,
  YELLOW_MARK,
  cellLevel,
  hasYellow,
  specNotNeeded,
} from "@/components/judge/cellLevel";
import type { RequiredColumns } from "@/lib/api/judge";
import type { EditChecks, EditLevel } from "@/lib/api/history";
import { primaryColumn } from "@/components/judge/groupDiff";
import { shown } from "@/lib/format";
import { T } from "@/lib/text/common";
import { DOC_VALUES, JUDGE } from "@/lib/text/judge";
import { hasDocValues } from "@/components/judge/DocValuesPopup";
import type { HistoryRow } from "@/lib/types/history";
// 전체 등록 사항 표는 검은 격자선 없이 연한 선만(12/08 LSY, 검은 선은 검역이력 표만)

const P = JUDGE.page;
// 문제 칸 색: components/judge/cellLevel.ts(12/08 LSY: 빨강 필수 · 노랑 참고)

export const MODEL_COLUMN = "한글 제품명(모델넘버)";
// 표 칸(체크박스 칸 제외) — 순서 = 복사 순서
// 위 신고건 요약표(제조업소 · 재질 · 실적)와 같은 흐름으로(12/01 A안)
export const COLOR_COLUMN = "색상";
const NOTE_COLUMN = "비고";
// 색상 칸은 늘 보임(12/01, B사 시트 모양). [근거]를 누르면 칸 아래에 근거가 열림(12/07, ColorCell)
const BASIC = [
  MODEL_COLUMN,
  JUDGE_COLUMNS.maker,
  JUDGE_COLUMNS.material,
  COLOR_COLUMN,
  JUDGE_COLUMNS.record,
];
const EDITABLE = new Set<string>([
  JUDGE_COLUMNS.material,
  JUDGE_COLUMNS.record,
  JUDGE_COLUMNS.maker,
  JUDGE_COLUMNS.spec,
]);

const th = {
  textAlign: "left",
  padding: space.xs,
  borderBottom: `1px solid ${colors.border}`,
  fontSize: font.sm,
} as const;
const td = {
  padding: space.xs,
  borderBottom: `1px solid ${colors.border}`,
  fontSize: font.md,
  verticalAlign: "top",
  overflow: "hidden",
  overflowWrap: "anywhere",
  whiteSpace: "pre-line", // 세트 실적접수번호처럼 칸 안 줄바꿈(12/10)
} as const;

// 칸 너비(px). 이름에 든 낱말로 정한다 — 모든 신고건 표가 같은 값을 쓴다(12/04)
const WIDE = ["제품명", "제조사", "재질 (", "실적접수번호", "비고"];
function colWidth(column: string): number {
  if (WIDE.some((w) => column.includes(w))) return 230;
  if (
    column.includes("B/L") ||
    column.includes("화물관리번호") ||
    column.includes("재질 구분")
  )
    return 150;
  return 110;
}

function text(row: HistoryRow, column: string): string {
  if (column === MODEL_COLUMN)
    return String(shown(row.cells[MODEL_COLUMN]) ?? row.model);
  return String(shown(row.cells[column]) ?? "");
}

export function DeclarationRowsTable({
  rows,
  activeId,
  onOpen,
  onEdit,
  onSource,
  editChecks,
  attention,
  decl,
  columns,
  keyColumn,
  onDelete,
  req = null,
  onChanged,
}: {
  rows: HistoryRow[];
  activeId: string | null;
  /** 없으면 제품명은 글자만(12/03: 아래 상세 패널 없앰 — 근거는 칸의 [근거] 창에서) */
  onOpen?: (row: HistoryRow) => void;
  onEdit: (row: HistoryRow, column: string) => void;
  /** 서류로 채운 칸을 누르면 서류별 값 팝업(12/13 LSY). 없으면 글자만 */
  onSource?: (row: HistoryRow, column: string) => void;
  /** 고친 칸 검사(KHS GET /history/edit-checks): 오류 실선·서류와 다름 점선·문제없음 초록(12/13) */
  editChecks?: EditChecks;
  attention: (row: HistoryRow) => string;
  /** 이 행들이 속한 신고건의 묶음 값. 같은 값은 흐리게, 다를 때만 진하게(12/01 B안) */
  decl?: { factoryCode: string; material: string; recordNos: string[] };
  /** 보여 줄 칸(검역이력 시트 순서, 12/03 회의). 없으면 예전 5칸 */
  columns?: string[];
  /** 맨 앞 기준 칸을 화면 전체에서 하나로(12/04: 신고건마다 칸 순서가 달라지지 않게) */
  keyColumn?: string;
  /** 행 지우기(12/08 LSY: 같은 B/L에 남은 '인보이스·PL 자료 추가 필요' 빈 행 정리). 승인 행은 버튼 없음 */
  onDelete?: (row: HistoryRow) => void;
  /** 칸 경고 2단계 기준(12/08 LSY, page에서 한 번만 받아 내려줌). 없으면 예전처럼 문제 칸 모두 빨강 */
  req?: RequiredColumns | null;
  /** 색상 칸 [이 값으로 확인] 뒤 다시 불러오기(12/09) */
  onChanged?: () => void;
}) {
  const base = columns?.length ? columns : BASIC;
  // 맨 앞 = 기준 칸(A사 모델명 / B사 실적번호, 12/04). '구분' 열은 정신없어 뺌(12/04, 탭 5·드라이브 시트에만)
  const key = keyColumn ?? primaryColumn(rows, MODEL_COLUMN);
  const COLS = [key, ...base.filter((c) => c !== key)];
  const sameAsDecl = (column: string, value: string): boolean => {
    if (!decl || !value) return false;
    if (column === JUDGE_COLUMNS.material)
      return !!decl.material && value.trim() === decl.material.trim();
    if (column === JUDGE_COLUMNS.record)
      return decl.recordNos.some((n) => n && value.startsWith(n));
    if (column === JUDGE_COLUMNS.maker)
      return !!decl.factoryCode && value.includes(decl.factoryCode);
    return false;
  };
  const values = rows.map((r) => COLS.map((c) => text(r, c)));
  const grid = useSheetGrid(values, ({ r, c }) => {
    if (EDITABLE.has(COLS[c]) && rows[r]) onEdit(rows[r], COLS[c]);
  });

  return (
    <div style={{ overflowX: "auto" }}>
      <table
        ref={grid.ref}
        onKeyDown={grid.onKeyDown}
        // 엑셀처럼 신고건이 달라도 칸 너비가 같게(12/04): 고정 너비 + 넘치면 가로 스크롤
        style={{
          width: COLS.reduce(
            (n, c) => n + colWidth(c),
            28 + (onDelete ? 32 : 0),
          ),
          tableLayout: "fixed",
          borderCollapse: "collapse",
        }}
        aria-label={P.gridLabel}
      >
        <colgroup>
          <col style={{ width: 28 }} />
          {COLS.map((c) => (
            <col key={c} style={{ width: colWidth(c) }} />
          ))}
          {onDelete && <col style={{ width: 32 }} />}
        </colgroup>
        <thead>
          <tr>
            <th style={{ ...th, width: 28 }} />
            {COLS.map((c) => (
              <th key={c} style={{ ...th, whiteSpace: "nowrap" }} title={c}>
                {c.split(" (")[0]}
              </th>
            ))}
            {onDelete && <th style={{ ...th, width: 32 }} />}
          </tr>
        </thead>
        <tbody>
          {rows.map((row, r) => {
            const rowIds = new Set(rows.map((x) => x.row_id));
            const setParents = new Set(rows.map((x) => x.parent_row_id).filter((x): x is string => !!x));
            const why = attention(row);
            // 표에 안 보이는 칸(반입일 등) 때문에 ⚠가 뜰 수도 있어서 행의 모든 칸을 본다(12/09 LSY)
            const allCols = [
              ...new Set([
                ...COLS,
                ...(req?.required ?? []),
                ...Object.keys(row.cells),
              ]),
            ];
            const redCols = allCols.filter(
              (col) => cellLevel(row, col, req) === "red",
            );
            const yellowCols = allCols.filter(
              (col) => cellLevel(row, col, req) === "yellow",
            );
            const tip = P.issueCols(redCols, yellowCols) || why;
            return (
              <tr
                key={row.row_id}
                style={{
                  color: row.status === "승인" ? colors.approved : colors.text,
                  // 12/07 LSY: 행 전체 빨강 대신 문제 칸만 칠함(앞 ⚠ 표시는 유지)
                  background: "transparent",
                  // 상세를 연 제품: 굵은 왼쪽 줄 + 파란 테두리 + '보는 중'(12/01: 무엇을 눌렀는지 더 잘 보이게)
                  boxShadow:
                    activeId === row.row_id
                      ? `inset 6px 0 0 ${colors.primary}, inset 0 0 0 2px ${colors.primary}`
                      : undefined,
                }}
              >
                {/* 마우스 올림 범위 = 칸 전체(12/09 LSY: ⚠ 글자만으로는 너무 작아 잘 안 잡힘) */}
                <td
                  title={why || hasYellow(row, COLS, req) ? tip : undefined}
                  style={{ ...td, whiteSpace: "nowrap" }}
                >
                  {why ? (
                    <span
                      title={tip}
                      aria-label={tip}
                      style={{
                        color: colors.mismatch,
                        fontWeight: 700,
                        marginLeft: 4, // 짝 행은 연결선 오른쪽으로
                      }}
                    >
                      ⚠
                    </span>
                  ) : (
                    hasYellow(row, COLS, req) && (
                      <span
                        title={tip}
                        aria-label={tip}
                        style={{
                          color: YELLOW_MARK,
                          fontWeight: 700,
                          marginLeft: 4,
                        }}
                      >
                        ⚠
                      </span>
                    )
                  )}
                </td>
                {COLS.map((column, c) => {
                  const value = values[r][c];
                  const level = cellLevel(row, column, req);
                  // 구글 시트에서 고친 칸(12/11 LSY): 검역이력 표와 같은 보라 테두리
                  const fromSheet = (row.cells[column]?.evidence ?? []).some((e) => e.source === "MANUAL" && e.ref === "sheet");
                  // 담당자가 고친 칸(12/13): ✎ + 원래 값, 검사 결과로 테두리(오류 > 서류와 다름 > 문제없음)
                  const fieldNow = row.cells[column];
                  const changed = fieldNow?.final_value !== null && fieldNow?.final_value !== undefined;
                  const ed = editChecks?.[row.row_id]?.[column];
                  const edLevel: EditLevel | null = fromSheet ? null : (ed?.level ?? (changed ? "ok" : null));
                  const editTitle = changed
                    ? [
                        `${P.editedMark} ${P.editedOriginal}: ${fieldNow?.ai_value ?? P.editedNone}`,
                        ed && ed.level !== "ok" ? `${ed.level === "error" ? P.editError : P.editNote}: ${ed.reason}` : "",
                      ].filter(Boolean).join(" · ")
                    : "";
                  return (
                    <td
                      key={column}
                      {...grid.cellProps(r, c)}
                      style={{
                        ...td,
                        // 세트 나눔(12/10 LSY): 첫 칸에 연결선 자리, 짝 행은 들여쓰고 글자 조금 작게
                        ...(c === 0 && (row.parent_row_id || setParents.has(row.row_id))
                          ? { position: "relative" as const, paddingLeft: row.parent_row_id ? 30 : undefined }
                          : {}),
                        ...(row.parent_row_id ? { fontSize: font.sm } : {}),
                        outline: fromSheet ? `2px solid ${SHEET_PURPLE}` : edLevel ? editOutline(edLevel) : "none",
                        outlineOffset: fromSheet || edLevel ? -2 : undefined,
                        // 탭 4는 선택 테두리 없음(12/01). 빨강 칸만 왼쪽 굵은 줄
                        boxShadow:
                          level === "red"
                            ? `inset 3px 0 0 ${colors.mismatch}`
                            : "none",
                        cursor: "cell",
                        // 문제 칸만 연한 빨강 + 왼쪽 굵은 빨간 줄(색만이 아니라 줄로도 보이게, 12/07)
                        // 12/08: 빨강 = 꼭 필요한 칸(굵은 줄), 노랑 = 참고(점선) — 색만이 아니라 줄 모양·글자로도
                        ...(level === "red"
                          ? { background: colors.mismatchSoft }
                          : level === "yellow"
                            ? {
                                background: YELLOW_BG,
                                color: YELLOW_INK,
                                fontWeight: 700,
                              }
                            : {}),
                      }}
                      title={
                        [
                          editTitle,
                          level === "red" ? P.levelRed : level === "yellow" ? P.levelYellow : "",
                        ]
                          .filter(Boolean)
                          .join(" · ") || undefined
                      }
                    >
                      {c === 0 && (
                        <SetLine
                          parent={setParents.has(row.row_id)}
                          child={!!row.parent_row_id && rowIds.has(row.parent_row_id)}
                        />
                      )}
                      {changed && !fromSheet && (
                        <span aria-label={P.editedMark} style={{ color: ed?.level === "error" ? EDIT_RED : colors.edited, marginRight: 2, fontSize: font.sm }}>
                          {ed?.level === "error" ? "⛔" : "✎"}
                        </span>
                      )}
                      <span>
                        {column === MODEL_COLUMN && !onOpen ? (
                          <>
                            <span
                              style={{ fontWeight: 700, whiteSpace: "nowrap" }}
                            >
                              {value}
                            </span>
                            {row.is_part && <Badge tone="info">{P.part}</Badge>}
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
                            {row.is_part && <Badge tone="info">{P.part}</Badge>}
                            {activeId === row.row_id && (
                              <Badge tone="info">{P.viewing}</Badge>
                            )}
                          </>
                        ) : column === NOTE_COLUMN && value.includes("⚠") ? (
                          // 판단 수정은 ⚠️마다 한 줄, 누르면 전체(12/04 LSY: 행 높이가 길어져도 됨)
                          <NoteCell text={value} />
                        ) : column === COLOR_COLUMN ? (
                          <ColorCell
                            row={row}
                            column={column}
                            value={value}
                            req={req}
                            onChanged={onChanged}
                          />
                        ) : !EDITABLE.has(column) ||
                          (!value && specNotNeeded(row, column, req)) ? (
                          // 제품명은 줄을 바꿔 전부 보임(12/08 LSY: 영문 제품명이 '…'로 잘려 재질 구분 판단을 못 봄)
                          <span
                            title={onSource && hasDocValues(column) ? `${value} — ${DOC_VALUES.open}` : value}
                            role={onSource && hasDocValues(column) ? "button" : undefined}
                            tabIndex={onSource && hasDocValues(column) ? 0 : undefined}
                            onClick={onSource && hasDocValues(column) ? () => onSource(row, column) : undefined}
                            onMouseEnter={
                              onSource && hasDocValues(column)
                                ? (e) => {
                                    e.currentTarget.style.textDecoration = "underline";
                                  }
                                : undefined
                            }
                            onMouseLeave={
                              onSource && hasDocValues(column)
                                ? (e) => {
                                    e.currentTarget.style.textDecoration = "none";
                                  }
                                : undefined
                            }
                            onKeyDown={
                              onSource && hasDocValues(column)
                                ? (e) => {
                                    if (e.key === "Enter") onSource(row, column);
                                  }
                                : undefined
                            }
                            style={
                              onSource && hasDocValues(column)
                                ? {
                                    cursor: "pointer",
                                    textUnderlineOffset: 3,
                                    ...(column.includes("제품명")
                                      ? { display: "inline-block", maxWidth: "100%", whiteSpace: "normal", overflowWrap: "anywhere" }
                                      : { display: "inline-block", maxWidth: "100%", whiteSpace: "nowrap", overflow: "hidden", textOverflow: "ellipsis", verticalAlign: "bottom" }),
                                  }
                                : column.includes("제품명")
                                ? {
                                    display: "inline-block",
                                    maxWidth: "100%",
                                    whiteSpace: "normal",
                                    overflowWrap: "anywhere",
                                  }
                                : {
                                    display: "inline-block",
                                    maxWidth: "100%",
                                    whiteSpace: "nowrap",
                                    overflow: "hidden",
                                    textOverflow: "ellipsis",
                                    verticalAlign: "bottom",
                                  }
                            }
                          >
                            {value || (onSource && hasDocValues(column) ? <span style={{ color: colors.muted }}>—</span> : value)}
                          </span>
                        ) : (
                          <span
                            style={{
                              display: "inline-flex",
                              gap: space.xs,
                              alignItems: "baseline",
                              flexWrap: "wrap",
                              minWidth: 0,
                            }}
                          >
                            <span
                              style={{ color: colors.text, fontWeight: 600 }} // 12/04: 신고건 기준과 같아도 흐리게 하지 않음(안 보인다는 피드백), 설명은 마우스로
                              title={
                                sameAsDecl(column, value)
                                  ? P.sameAsDecl
                                  : undefined
                              }
                            >
                              {value || (
                                <span style={{ color: colors.needCheck }}>
                                  {T.noData}
                                </span>
                              )}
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
                        {level === "yellow" && !value
                          ? P.levelYellowEmpty
                          : null}
                      </span>
                    </td>
                  );
                })}
                {onDelete && (
                  <td style={{ ...td, textAlign: "center" }}>
                    {row.status !== "승인" && (
                      <button
                        type="button"
                        onClick={() => onDelete(row)}
                        title={P.deleteRow}
                        aria-label={P.deleteRow}
                        style={{
                          border: "none",
                          background: "none",
                          cursor: "pointer",
                          color: colors.muted,
                          padding: 0,
                          fontSize: font.lg,
                        }}
                      >
                        ×
                      </button>
                    )}
                  </td>
                )}
              </tr>
            );
          })}
        </tbody>
      </table>
      {/* 사용법 안내는 탭 4 아래에 한 번만(12/01). 여기서는 복사했을 때만 알림 */}
      {grid.copied && (
        <div
          style={{
            fontSize: font.sm,
            color: colors.muted,
            marginTop: space.xs,
          }}
        >
          {P.gridCopied}
        </div>
      )}
    </div>
  );
}


/** 세트 나눔 연결선(12/10 LSY): 원래 행 첫 칸 글자 아래에서 내려와 짝 행 글자 앞으로 둥글게 꺾이는 굵은 선 */
const EDIT_RED = "#b3261e"; // 고친 칸 검사 색(FinalEditTable과 같은 색, 12/13)
const EDIT_GREEN = "#2e7d32";
const editOutline = (lv: EditLevel) =>
  lv === "error" ? `2px solid ${EDIT_RED}` : lv === "note" ? `1px dashed ${EDIT_RED}` : `2px solid ${EDIT_GREEN}`;
const SHEET_PURPLE = "#7b1fa2"; // 구글 시트에서 고친 칸(FinalEditTable과 같은 색)
const SET_LINE = `3px solid ${colors.primary}55`; // 웹 강조색(tokens)을 연하게(12/10 LSY)
const SET_X = 10;
function SetLine({ parent, child }: { parent: boolean; child: boolean }) {
  const base = { position: "absolute" as const, left: SET_X, pointerEvents: "none" as const };
  return (
    <>
      {parent && <span aria-hidden style={{ ...base, top: 30, bottom: -1, borderLeft: SET_LINE }} />}
      {child && (
        <span
          aria-hidden
          title={JUDGE.specSet.childMark}
          style={{
            ...base,
            top: -1,
            height: 16,
            width: 14,
            borderLeft: SET_LINE,
            borderBottom: SET_LINE,
            borderBottomLeftRadius: 9,
          }}
        />
      )}
    </>
  );
}
