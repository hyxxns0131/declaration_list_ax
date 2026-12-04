"use client";
// 탭 2 실적 거르기 줄 — 탭 4 거르기(RowFilter)와 같은 모양(12/04):
// [상태▼] [날짜 기준▼ 시작~끝] [칸▼ 글자] AND [칸▼ 글자] + 개수. 화면에서만 거른다(서버 다시 부르지 않음). 담당: LSY
import { colors, font, space } from "@/components/ui/tokens";
import type { PreciseRecord } from "@/lib/types/registry";

export type RecStatus =
  | "usable"
  | "check"
  | "유효"
  | "만료 임박"
  | "만료"
  | "all";
export type RecordFilterState = {
  status: RecStatus;
  dateCol: DateCol;
  from: string;
  to: string;
  f1: FieldKey;
  v1: string;
  f2: FieldKey;
  v2: string;
  /** 목록에서 고르는 거르기(12/04 LSY, 기존 실적 시트 필터처럼): 제조사·재질 구분·모델. '' = 전체 */
  maker: string;
  spec: string;
  model: string;
};

const STATUS: [RecStatus, string][] = [
  ["usable", "사용 가능"],
  ["check", "확인할 것만"],
  ["유효", "유효"],
  ["만료 임박", "만료 임박"],
  ["만료", "만료"],
  ["all", "전체"],
];
type DateCol = "approved_on" | "expires_on" | "applied_on";
const DATES: [DateCol, string][] = [
  ["approved_on", "승인일"],
  ["expires_on", "만료일"],
  ["applied_on", "신청일"],
];
type FieldKey = "any" | "record_no" | "factory" | "model" | "material" | "memo";
const FIELDS: [FieldKey, string][] = [
  ["any", "모든 칸"],
  ["record_no", "실적번호"],
  ["factory", "제조업소"],
  ["model", "모델"],
  ["material", "재질"],
  ["memo", "메모"],
];

export const emptyRecordFilter = (): RecordFilterState => ({
  status: "usable",
  dateCol: "approved_on",
  from: "",
  to: "",
  f1: "record_no",
  v1: "",
  f2: "factory",
  v2: "",
  maker: "",
  spec: "",
  model: "",
});

const makerOf = (r: PreciseRecord) =>
  (r.factory_name || r.factory_code || "").trim();
const NO_VALUE = "(비어 있음)";

/** 고르기 목록(가나다 순): 실적에 있는 제조사·재질 구분·모델 */
export function recordOptions(records: PreciseRecord[]): {
  maker: string[];
  spec: string[];
  model: string[];
} {
  const uniq = (xs: string[]) =>
    [...new Set(xs.map((x) => x.trim() || NO_VALUE))].sort((a, b) =>
      a.localeCompare(b, "ko"),
    );
  return {
    maker: uniq(records.map(makerOf)),
    spec: uniq(records.map((r) => r.spec_class ?? "")),
    model: uniq(records.flatMap((r) => r.products)).filter(
      (m) => m !== NO_VALUE,
    ),
  };
}

const pick = (want: string, got: string) =>
  !want || (want === NO_VALUE ? !got.trim() : got.trim() === want);

function text(r: PreciseRecord, f: FieldKey): string {
  switch (f) {
    case "record_no":
      return r.record_no;
    case "factory":
      return [r.factory_code, r.factory_name, r.factory_address].join(" ");
    case "model":
      return [
        ...r.products,
        ...r.product_names,
        ...r.uses.map((u) => u.model),
      ].join(" ");
    case "material":
      return r.materials.join(" ");
    case "memo":
      return r.memo;
    default:
      return (
        ["record_no", "factory", "model", "material", "memo"] as FieldKey[]
      )
        .map((k) => text(r, k))
        .join(" ");
  }
}

/** 확인할 것: 메모에 '확인 필요'·승인일 없음·제조업소 코드 없음·재질 없음 */
export const needsCheck = (r: PreciseRecord): boolean =>
  r.memo.includes("확인 필요") ||
  !r.approved_on ||
  !r.factory_code ||
  r.materials.length === 0;

const has = (hay: string, needle: string) =>
  !needle.trim() ||
  hay
    .toLowerCase()
    .replace(/\s/g, "")
    .includes(needle.toLowerCase().replace(/\s/g, ""));

export function passesRecord(r: PreciseRecord, f: RecordFilterState): boolean {
  const s = f.status;
  if (s === "usable" && r.status !== "유효" && r.status !== "만료 임박")
    return false;
  if (s === "check" && !needsCheck(r)) return false;
  if (s !== "usable" && s !== "check" && s !== "all" && r.status !== s)
    return false;
  const d = (r[f.dateCol] ?? "").slice(0, 10);
  if ((f.from || f.to) && !d) return false;
  if (f.from && d < f.from) return false;
  if (f.to && d > f.to) return false;
  if (!pick(f.maker, makerOf(r)) || !pick(f.spec, r.spec_class ?? ""))
    return false;
  if (f.model && !r.products.some((m) => m.trim() === f.model)) return false;
  return has(text(r, f.f1), f.v1) && has(text(r, f.f2), f.v2);
}

const box = {
  padding: space.xs,
  fontSize: font.sm,
  border: `1px solid ${colors.border}`,
  borderRadius: 6,
} as const;

export function RecordFilter({
  value,
  onChange,
  shown,
  total,
  options,
}: {
  value: RecordFilterState;
  onChange: (v: RecordFilterState) => void;
  shown: number;
  total: number;
  options?: { maker: string[]; spec: string[]; model: string[] };
}) {
  const set = (patch: Partial<RecordFilterState>) =>
    onChange({ ...value, ...patch });
  return (
    // 한 줄 유지(12/04): 줄바꿈 없이, 좁으면 옆으로 넘김
    <div
      style={{
        display: "flex",
        gap: space.xs,
        alignItems: "center",
        flexWrap: "nowrap",
        overflowX: "auto",
        whiteSpace: "nowrap",
      }}
    >
      <select
        aria-label="상태"
        title="사용 가능 = 유효·만료 임박"
        value={value.status}
        onChange={(e) => set({ status: e.target.value as RecStatus })}
        style={box}
      >
        {STATUS.map(([k, l]) => (
          <option key={k} value={k}>
            {l}
          </option>
        ))}
      </select>
      <select
        aria-label="날짜 기준"
        value={value.dateCol}
        onChange={(e) => set({ dateCol: e.target.value as DateCol })}
        style={box}
      >
        {DATES.map(([k, l]) => (
          <option key={k} value={k}>
            {l}
          </option>
        ))}
      </select>
      <input
        type="date"
        aria-label="시작일"
        value={value.from}
        onChange={(e) => set({ from: e.target.value })}
        style={box}
      />
      <span>~</span>
      <input
        type="date"
        aria-label="마지막 날"
        value={value.to}
        onChange={(e) => set({ to: e.target.value })}
        style={box}
      />
      {([1, 2] as const).map((n) => (
        <span
          key={n}
          style={{
            display: "inline-flex",
            gap: space.xs,
            alignItems: "center",
          }}
        >
          {n === 2 && <b style={{ fontSize: font.sm }}>AND</b>}
          <select
            aria-label={`조건 ${n} 칸`}
            title="제조업소 = 코드·이름·주소, 모델 = 모델·품명"
            value={n === 1 ? value.f1 : value.f2}
            onChange={(e) =>
              set(
                n === 1
                  ? { f1: e.target.value as FieldKey }
                  : { f2: e.target.value as FieldKey },
              )
            }
            style={box}
          >
            {FIELDS.map(([k, l]) => (
              <option key={k} value={k}>
                {l}
              </option>
            ))}
          </select>
          <input
            placeholder="찾을 글자"
            aria-label={`조건 ${n} 글자`}
            value={n === 1 ? value.v1 : value.v2}
            onChange={(e) =>
              set(n === 1 ? { v1: e.target.value } : { v2: e.target.value })
            }
            style={{ ...box, width: 110 }}
          />
        </span>
      ))}
      {options &&
        (
          [
            ["maker", "제조사"],
            ["spec", "재질 구분"],
            ["model", "모델"],
          ] as const
        ).map(([k, label]) => (
          <select
            key={k}
            aria-label={`${label} 고르기`}
            value={value[k]}
            onChange={(e) => set({ [k]: e.target.value })}
            style={{ ...box, maxWidth: 180, fontWeight: value[k] ? 700 : 400 }}
          >
            <option value="">{label}: 전체</option>
            {options[k].map((o) => (
              <option key={o} value={o}>
                {o}
              </option>
            ))}
          </select>
        ))}
      <span style={{ fontSize: font.sm, color: colors.muted }}>
        {shown} / {total}건
      </span>
    </div>
  );
}
