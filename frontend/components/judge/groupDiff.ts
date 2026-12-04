// 탭 4 펼친 표: '구분(같은 신고건 안 차이)' 열 + 맨 앞 기준 칸 자동 선택. 담당: LSY
// 구분 규칙은 드라이브 검역이력 시트(backend a3_judge/history_sheet.group_labels)와 같게 맞춘다.
import type { HistoryRow } from "@/lib/types/history";
import { shown } from "@/lib/format";

export const GROUP_COL = "구분(같은 신고건 안 차이)";
const MODEL = "모델";
const RECORD = "실적접수번호 (승인일)";
const DIFF_COLS = [MODEL, "영문 제품명", "색상", "한글 제품명(모델넘버)", "재질 구분 (깊이·용량·용도)", RECORD, "B/L Number"];

function val(r: HistoryRow, c: string): string {
  if (c === MODEL) return (r.model ?? "").trim();
  return String(shown(r.cells[c]) ?? "").trim();
}

/** 행 id → '칸: 값'. 행이 2개 이상이고 값이 갈리는 첫 칸. 숫자뿐인 모델(품목코드)은 맨 뒤로. */
export function groupLabels(rows: HistoryRow[]): Map<string, string> {
  const out = new Map<string, string>();
  if (rows.length < 2) return out;
  const vals = new Map(DIFF_COLS.map((c) => [c, rows.map((r) => val(r, c))]));
  const numeric = (vals.get(MODEL) ?? []).every((v) => !v || /^\d+$/.test(v));
  const order = numeric ? [...DIFF_COLS.filter((c) => c !== MODEL), MODEL] : DIFF_COLS;
  const pick = order.find((c) => new Set(vals.get(c)).size > 1);
  if (!pick) return out;
  rows.forEach((r, i) => out.set(r.row_id, `${pick}: ${vals.get(pick)?.[i] || "(빈 칸)"}`));
  return out;
}

/** 맨 앞 기준 칸: 행 절반 이상에 (숫자뿐이 아닌) 모델명이 있으면 모델 칸, 아니면 실적접수번호(B사).
 *  화주 설정 키(judge_primary_key, JUJ 요청 예정)가 생기면 그 값을 우선한다. */
export function primaryColumn(rows: HistoryRow[], modelColumn: string): string {
  const named = rows.filter((r) => { const m = (r.model ?? "").trim(); return m && !/^\d+$/.test(m); }).length;
  return rows.length && named * 2 >= rows.length ? modelColumn : RECORD;
}
