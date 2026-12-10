// 칸 경고 2단계(12/08 LSY). 빨강 = 꼭 있어야 하는데 없는 칸(또는 서류끼리 다름), 노랑 = 참고(값은 있는데 확인 필요,
// 또는 꼭 필요하지 않은 칸의 경고). 담당자 확정 값·승인 행은 경고 없음. 나중에 실적 관리 표에도 같은 방식으로.
"use client";

import { useEffect, useState } from "react";

import { getRequiredColumns, type RequiredColumns } from "@/lib/api/judge";
import { shown } from "@/lib/format";
import type { HistoryRow } from "@/lib/types/history";

export type CellLevel = "red" | "yellow" | null;

const WARN_FLAGS = new Set(["need_input", "need_check"]);

export function useRequiredColumns(): RequiredColumns | null {
  const [req, setReq] = useState<RequiredColumns | null>(null);
  useEffect(() => {
    getRequiredColumns()
      .then(setReq)
      .catch(() => setReq(null));
  }, []);
  return req;
}

function isRequired(row: HistoryRow, column: string, req: RequiredColumns | null): boolean {
  if (!req || !req.required.includes(column)) return false;
  if (column !== req.spec_column) return true;
  const mat = String(shown(row.cells[req.material_column]) ?? "");
  return req.spec_families.some((f) => mat.includes(f)); // 재질 구분은 유리·도자기·법랑·옹기일 때만
}

/** 재질 구분 칸인데 재질이 4종(유리·도자기·법랑·옹기)이 아니라 구분이 필요 없는 칸(12/08 LSY: '자료 없음' 안 띄움) */
export function specNotNeeded(row: HistoryRow, column: string, req: RequiredColumns | null): boolean {
  return !!req && column === req.spec_column && !isRequired(row, column, req);
}

/** 기준 목록을 못 받으면(null) 예전처럼 문제 표시가 있는 칸은 모두 빨강 */
export function cellLevel(row: HistoryRow, column: string, req: RequiredColumns | null): CellLevel {
  if (row.status === "승인") return null;
  const f = row.cells[column];
  if (f?.final_value != null) return null;
  const empty = !String(shown(f) ?? "").trim();
  const flag = f?.flag ?? "ok";
  if (flag === "mismatch") return "red";
  if (!req) return WARN_FLAGS.has(flag) ? "red" : null;
  if (isRequired(row, column, req)) {
    // 값이 있어도 성적서에 시험 항목(비소 등)이 빠진 칸만 빨강 — [확인] 한 번으로 넘기지 못하게(12/09 LSY).
    // 'need_input'이면 모두 빨강으로 했더니 빨강이 너무 늘어 되돌림
    if (empty || (flag === "need_input" && f?.evidence?.some((e) => e.ref.startsWith("report_gap|"))))
      return "red";
    return WARN_FLAGS.has(flag) ? "yellow" : null;
  }
  return WARN_FLAGS.has(flag) ? "yellow" : null;
}

export function hasRed(row: HistoryRow, columns: string[], req: RequiredColumns | null): boolean {
  return columns.some((c) => cellLevel(row, c, req) === "red");
}

/** 칸 색(12/08 LSY): 빨강 = 꼭 필요한 칸, 노랑 = 참고. 둘 다 칸 전체를 칠한다(알약은 글자가 잘려서 뺌).
 * 노랑은 검역이력 재질 색에는 노랑이 없다(12/08 뺌). */
export const YELLOW_BG = "#fff9db"; // 12/08: 힘 뺀 연노랑
export const YELLOW_INK = "#1f2937"; // 12/08: 노란 칸 글자는 검정 굵게(노란 글자는 읽기 어려움)
export const YELLOW_MARK = "#e0a800"; // 행 앞 노란 ⚠ (확인할 칸만 있을 때)

export function hasYellow(row: HistoryRow, columns: string[], req: RequiredColumns | null): boolean {
  return columns.some((c) => cellLevel(row, c, req) === "yellow");
}
