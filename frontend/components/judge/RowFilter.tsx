"use client";
// 거르기 줄 — 회사 프로그램 모양(12/01 피드백): [상태▼] [날짜 기준▼ 시작~끝] [칸▼ 값] AND [칸▼ 값] + 개수.
// - 상태: 진행 중(승인 제외) · 확인할 것만 · 전체(승인 포함)
// - 날짜: 반입일·선적일·입항일·검역 신고일자 중 하나로 기간 거르기(비우면 안 거름)
// - 조건 두 개를 AND로: 칸을 고르고 글자를 넣으면 그 칸에 글자가 들어 있는 행만. '모든 칸'은 행 전체에서 찾음
// 버튼은 없다. 화주는 한 명씩(여러 화주 섞기는 PM 결정 후). 담당: LSY
import { colors, font, space } from "@/components/ui/tokens";
import { shown } from "@/lib/format";
import { JUDGE } from "@/lib/text/judge";
import type { HistoryRow } from "@/lib/types/history";

const R = JUDGE.rowFilter;
export const ANY = ""; // 모든 칸
export const DATE_COLS = ["반입일", "선적일", "입항일", "검역 신고일자"];

export type RowStatus = "active" | "check" | "all";
export type RowFilterState = {
  status: RowStatus;
  dateCol: string;
  from: string; // YYYY-MM-DD
  to: string;
  f1: string;
  v1: string;
  f2: string;
  v2: string;
};

export const emptyFilter = (status: RowStatus): RowFilterState => ({
  status,
  dateCol: "반입일",
  from: "",
  to: "",
  f1: "B/L Number",
  v1: "",
  f2: "제조사",
  v2: "",
});

const CHECK_FLAGS = new Set(["need_check", "mismatch", "need_input"]);

export function needsCheck(row: HistoryRow): boolean {
  if (row.status === "승인") return false;
  if (row.status === "확인 필요" || row.status === "자료 추가 필요") return true;
  return Object.values(row.cells).some((c) => CHECK_FLAGS.has(c.flag) && c.final_value == null);
}

function cellText(row: HistoryRow, col: string): string {
  if (col === ANY) return [row.model, ...Object.values(row.cells).map((c) => String(shown(c) ?? ""))].join(" ");
  return String(shown(row.cells[col]) ?? "");
}

const day = (v: string) => {
  const m = /^(\d{4})[-./]?(\d{1,2})[-./]?(\d{1,2})/.exec(v.trim());
  return m ? `${m[1]}-${m[2].padStart(2, "0")}-${m[3].padStart(2, "0")}` : "";
};

/** 상태·날짜·두 조건을 모두 통과하는지. extra = 행 밖의 글자(신고건 묶음 값 등, '모든 칸' 찾기에 포함) */
export function passes(row: HistoryRow, f: RowFilterState, extra = "", check = needsCheck): boolean {
  if (f.status !== "all" && row.status === "승인") return false;
  if (f.status === "check" && !check(row)) return false;
  if (f.from || f.to) {
    const d = day(cellText(row, f.dateCol));
    if (!d || (f.from && d < f.from) || (f.to && d > f.to)) return false;
  }
  for (const [col, v] of [
    [f.f1, f.v1],
    [f.f2, f.v2],
  ]) {
    const q = v.trim().toLowerCase();
    if (!q) continue;
    const text = (cellText(row, col) + (col === ANY ? ` ${extra}` : "")).toLowerCase();
    if (!text.includes(q)) return false;
  }
  return true;
}

const box = {
  padding: "3px 6px",
  border: `1px solid ${colors.border}`,
  borderRadius: 6,
  font: "inherit",
  fontSize: font.sm,
  background: colors.bg,
  color: colors.text,
} as const;

function short(col: string) {
  return col.split(" (")[0];
}

export function RowFilter({
  value,
  onChange,
  columns,
  shown: visible,
  total,
  unit,
}: {
  value: RowFilterState;
  onChange: (v: RowFilterState) => void;
  columns: string[];
  shown: number;
  total: number;
  unit: string;
}) {
  const set = (patch: Partial<RowFilterState>) => onChange({ ...value, ...patch });
  const filtered = visible < total || !!(value.from || value.to || value.v1.trim() || value.v2.trim());
  const colSelect = (id: string, v: string, key: "f1" | "f2") => (
    <select id={id} aria-label={R.field} value={v} onChange={(e) => set({ [key]: e.target.value })} style={{ ...box, flex: "0 1 130px", minWidth: 90, maxWidth: 150 }}>
      <option value={ANY}>{R.anyCol}</option>
      {columns.map((c) => (
        <option key={c} value={c}>
          {short(c)}
        </option>
      ))}
    </select>
  );
  return (
    <div
      role="search"
      // 한 줄 유지(12/01: 사이드바를 열면 아래로 잘려 내려감) — 글자 칸이 줄어들고, 그래도 좁으면 가로 스크롤
      style={{ display: "flex", gap: 4, alignItems: "center", flexWrap: "nowrap", overflowX: "auto", fontSize: font.sm, marginBottom: space.xs, paddingBottom: 2 }}
    >
      <select id="rf-status" title={R.statusHint} aria-label={R.status} value={value.status} onChange={(e) => set({ status: e.target.value as RowStatus })} style={{ ...box, flex: "0 0 auto" }}>
        <option value="active">{R.statusActive}</option>
        <option value="check">{R.statusCheck}</option>
        <option value="all">{R.statusAll}</option>
      </select>
      <select id="rf-datecol" aria-label={R.dateCol} value={value.dateCol} onChange={(e) => set({ dateCol: e.target.value })} style={{ ...box, flex: "0 0 auto" }}>
        {DATE_COLS.map((c) => (
          <option key={c} value={c}>
            {c}
          </option>
        ))}
      </select>
      <input id="rf-from" type="date" aria-label={R.from} value={value.from} onChange={(e) => set({ from: e.target.value })} style={{ ...box, flex: "0 1 128px", minWidth: 100 }} />
      <span style={{ color: colors.muted }}>~</span>
      <input id="rf-to" type="date" aria-label={R.to} value={value.to} onChange={(e) => set({ to: e.target.value })} style={{ ...box, flex: "0 1 128px", minWidth: 100 }} />
      {colSelect("rf-f1", value.f1, "f1")}
      <input id="rf-v1" type="search" aria-label={R.value} placeholder={R.value} value={value.v1} onChange={(e) => set({ v1: e.target.value })} style={{ ...box, flex: "1 1 110px", minWidth: 64 }} />
      <span style={{ fontWeight: 700, color: colors.muted, flex: "0 0 auto" }}>AND</span>
      {colSelect("rf-f2", value.f2, "f2")}
      <input id="rf-v2" type="search" aria-label={R.value} placeholder={R.value} value={value.v2} onChange={(e) => set({ v2: e.target.value })} style={{ ...box, flex: "1 1 110px", minWidth: 64 }} />
      {/* 검색 버튼 없이 바로 걸러진다(12/01) — 걸러졌으면 개수를 파랗게, [초기화]로 한 번에 비우기 */}
      <span style={{ marginLeft: "auto", display: "inline-flex", gap: space.sm, alignItems: "center", flex: "0 0 auto", whiteSpace: "nowrap" }}>
        {filtered && (
          <button
            type="button"
            onClick={() => onChange({ ...emptyFilter(value.status), status: value.status })}
            style={{ background: "none", border: "none", padding: 0, cursor: "pointer", color: colors.primary, font: "inherit", textDecoration: "underline" }}
          >
            {R.reset}
          </button>
        )}
        <span style={{ color: filtered ? colors.primary : colors.muted, fontWeight: filtered ? 700 : 400 }}>{R.count(visible, total, unit)}</span>
      </span>
    </div>
  );
}
