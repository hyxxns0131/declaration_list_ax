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
    if (empty) return "red";
    return WARN_FLAGS.has(flag) ? "yellow" : null;
  }
  return WARN_FLAGS.has(flag) ? "yellow" : null;
}

export function hasRed(row: HistoryRow, columns: string[], req: RequiredColumns | null): boolean {
  return columns.some((c) => cellLevel(row, c, req) === "red");
}

/** 노랑(참고) 칸은 칸을 칠하지 않고 글자만 노란 알약으로(12/08 LSY, 실적 관리 표와 같은 모양). 빨강은 칸 전체 */
export const yellowPill = {
  display: "inline-block",
  padding: "1px 8px",
  borderRadius: 999,
  background: "#fff3c4",
  color: "#7a5b00",
  fontWeight: 700,
} as const;
