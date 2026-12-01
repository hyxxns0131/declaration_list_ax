"use client";
// 행이 많을 때(화주당 100~400행, 12/01) 거르기 줄: 찾기 칸 1개 + 체크 2개 + 개수. 버튼은 없다. 담당: LSY
// - 찾기: B/L·모델·제조사·재질 등 행 글자에 들어 있으면 보임
// - 확인할 것만: ⚠(확인 필요·자료 추가 필요·실적 없음)·불일치 칸이 있는 행만
// - 승인된 행 보기: 기본은 아직 승인 안 된 행만(지난 신고건이 쌓여도 이번 작업분만 보이게)
import { colors, font, space } from "@/components/ui/tokens";
import { shown } from "@/lib/format";
import { JUDGE } from "@/lib/text/judge";
import type { HistoryRow } from "@/lib/types/history";

const R = JUDGE.rowFilter;

export type RowFilterState = { q: string; onlyCheck: boolean; showApproved: boolean };

const CHECK_FLAGS = new Set(["need_check", "mismatch", "need_input"]);

export function needsCheck(row: HistoryRow): boolean {
  if (row.status === "승인") return false;
  if (row.status === "확인 필요" || row.status === "자료 추가 필요") return true;
  return Object.values(row.cells).some((c) => CHECK_FLAGS.has(c.flag) && c.final_value == null);
}

export function rowText(row: HistoryRow): string {
  return [row.model, ...Object.values(row.cells).map((c) => String(shown(c) ?? ""))].join(" ").toLowerCase();
}

/** 행 하나가 거르기를 통과하는지(신고건 키 글자 extra도 함께 찾는다) */
export function passes(row: HistoryRow, f: RowFilterState, extra = ""): boolean {
  if (!f.showApproved && row.status === "승인") return false;
  if (f.onlyCheck && !needsCheck(row)) return false;
  const q = f.q.trim().toLowerCase();
  if (q && !`${rowText(row)} ${extra.toLowerCase()}`.includes(q)) return false;
  return true;
}

export function RowFilter({
  value,
  onChange,
  shown: visible,
  total,
  unit,
  approved,
}: {
  value: RowFilterState;
  onChange: (v: RowFilterState) => void;
  shown: number;
  total: number;
  unit: string;
  approved: number;
}) {
  return (
    <div style={{ display: "flex", gap: space.sm, alignItems: "center", flexWrap: "wrap", fontSize: font.sm, marginBottom: space.xs }}>
      <input
        type="search"
        value={value.q}
        placeholder={R.placeholder}
        aria-label={R.placeholder}
        onChange={(e) => onChange({ ...value, q: e.target.value })}
        style={{ padding: "4px 8px", border: `1px solid ${colors.border}`, borderRadius: 6, minWidth: 220, font: "inherit" }}
      />
      <label style={{ display: "flex", gap: 4, alignItems: "center", cursor: "pointer" }}>
        <input type="checkbox" checked={value.onlyCheck} onChange={(e) => onChange({ ...value, onlyCheck: e.target.checked })} />
        {R.onlyCheck}
      </label>
      {approved > 0 && (
        <label style={{ display: "flex", gap: 4, alignItems: "center", cursor: "pointer" }}>
          <input type="checkbox" checked={value.showApproved} onChange={(e) => onChange({ ...value, showApproved: e.target.checked })} />
          {R.showApproved(approved)}
        </label>
      )}
      <span style={{ color: colors.muted, marginLeft: "auto" }}>{R.count(visible, total, unit)}</span>
    </div>
  );
}
