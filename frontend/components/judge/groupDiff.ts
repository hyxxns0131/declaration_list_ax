// 탭 4 펼친 표: '구분(같은 신고건 안 차이)' 열 + 맨 앞 기준 칸 자동 선택. 담당: LSY
// 구분 규칙은 드라이브 검역이력 시트(backend a3_judge/history_sheet.group_labels)와 같게 맞춘다.
import type { HistoryRow } from "@/lib/types/history";
import { shown } from "@/lib/format";

export const GROUP_COL = "구분(같은 신고건 안 차이)";
export const SAME = "모든 칸 같음(중복 행인지 확인)";
const MODEL = "모델";
const DIFF_MAX = 2; // 차이 칸은 핵심 2개까지만
const RECORD = "실적접수번호 (승인일)";
const DIFF_COLS = [MODEL, "영문 제품명", "색상", "한글 제품명(모델넘버)", "재질 구분 (깊이·용량·용도)", RECORD, "B/L Number"];

function val(r: HistoryRow, c: string): string {
  if (c === MODEL) return (r.model ?? "").trim();
  return String(shown(r.cells[c]) ?? "").trim();
}

/** 행 id → '칸: 값'. 행이 2개 이상이고 값이 갈리는 칸 2개까지. 숫자뿐인 모델(품목코드)은 다른 칸이 없을 때만. */
export function groupLabels(rows: HistoryRow[], extra: string[] = []): Map<string, string> {
  const out = new Map<string, string>();
  if (rows.length < 2) return out;
  // 12/04: 주요 칸이 다 같으면 나머지 칸(입수·카톤·가격 등, 화면 칸 순서)에서 다른 첫 칸. 그래도 같으면 '같은 값'
  const cols = [...DIFF_COLS, ...extra.filter((c) => !DIFF_COLS.includes(c) && c !== "비고")];
  const vals = new Map(cols.map((c) => [c, rows.map((r) => val(r, c))]));
  const numeric = (vals.get(MODEL) ?? []).every((v) => !v || /^\d+$/.test(v));
  // 12/04 LSY: 갈리는 칸 중 핵심 2개까지(A사·B사 같은 규칙). 숫자뿐인 모델은 다른 칸이 없을 때만
  const differs = (c: string) => new Set(vals.get(c)).size > 1;
  let picks = cols.filter((c) => differs(c) && !(c === MODEL && numeric)).slice(0, DIFF_MAX);
  if (!picks.length && differs(MODEL)) picks = [MODEL];
  if (!picks.length) {
    rows.forEach((r) => out.set(r.row_id, SAME));
    return out;
  }
  rows.forEach((r, i) => out.set(r.row_id, picks.map((c) => `${c}: ${vals.get(c)?.[i] || "(빈 칸)"}`).join(" · ")));
  return out;
}

/** 화주 하나에 구분 칸 1개로 통일(12/04 LSY): 신고건마다 다른 칸이 아니라, 여러 행 신고건에서 값이 가장 자주 갈리는 칸 1개.
 *  같으면 DIFF_COLS 순서. 숫자뿐인 모델(품목코드)은 다른 칸이 하나도 안 갈릴 때만. 갈리는 칸이 없으면 ''. */
export function shipperDiffColumn(groups: HistoryRow[][], extra: string[] = []): string {
  const cols = [...DIFF_COLS, ...extra.filter((c) => !DIFF_COLS.includes(c) && c !== "비고")];
  const multi = groups.filter((g) => g.length > 1);
  const all = multi.flat();
  const numeric = all.every((r) => { const m = val(r, MODEL); return !m || /^\d+$/.test(m); });
  const count = (c: string) => multi.filter((g) => new Set(g.map((r) => val(r, c))).size > 1).length;
  let best = "";
  let top = 0;
  for (const c of cols) {
    if (c === MODEL && numeric) continue;
    const n = count(c);
    if (n > top) { best = c; top = n; }
  }
  if (!best && numeric && count(MODEL) > 0) best = MODEL;
  return best;
}

/** 화주 설정 '자료 폴더 검색 기준'(folder_search_basis, JUJ 12/05)으로 구분 칸을 고정(12/07 LSY).
 *  행 값으로 세면 PC마다 데이터가 달라 칸이 달라졌다 → 설정이 있으면 설정으로, 없을 때만 자동.
 *  model → 모델, record → 영문 제품명(실적번호 기준 화주는 같은 실적 안에서 제품명이 갈림, 확인 필요). */
export const DIFF_BY_BASIS: Record<string, string> = { model: MODEL, record: "영문 제품명" };

export function fixedDiffColumn(basis: unknown): string | null {
  return typeof basis === "string" ? (DIFF_BY_BASIS[basis] ?? null) : null;
}

/** 구분 칸에 보일 값(칸 이름은 머리글에, 값만). */
export function diffValue(r: HistoryRow, col: string): string {
  return col ? val(r, col) || "(빈 칸)" : "";
}

/** 맨 앞 기준 칸: 행 절반 이상에 (숫자뿐이 아닌) 모델명이 있으면 모델 칸, 아니면 실적접수번호(B사).
 *  화주 설정 키(judge_primary_key, JUJ 요청 예정)가 생기면 그 값을 우선한다. */
export function primaryColumn(rows: HistoryRow[], modelColumn: string): string {
  const named = rows.filter((r) => { const m = (r.model ?? "").trim(); return m && !/^\d+$/.test(m); }).length;
  return rows.length && named * 2 >= rows.length ? modelColumn : RECORD;
}
