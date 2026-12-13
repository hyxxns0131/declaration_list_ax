"use client";
// 탭 2 실적 거르기 줄(12/05 LSY 정리): [상태▼] [제조사▼] [재질▼] [모델▼] [찾기 글자] + 개수.
// 글자 조건 AND·날짜 기간은 뺐다(한 줄에 다 안 들어가고 기존 실적 시트 필터처럼 고르기만 남김).
// 화면에서만 거른다(서버 다시 부르지 않음). 담당: LSY
import { colors, font, space } from "@/components/ui/tokens";
import type { PreciseRecord } from "@/lib/types/registry";

export type RecStatus = "usable" | "유효" | "만료 임박" | "만료" | "all";
export type RecordFilterState = {
  status: RecStatus;
  /** 목록에서 고르기: 제조사·재질·모델. '' = 전체 */
  maker: string;
  material: string;
  model: string;
  /** 찾을 글자 1칸(모든 칸에서: 실적번호·제조업소·모델·품명·재질·메모) */
  q: string;
};

const STATUS: [RecStatus, string][] = [
  ["usable", "사용 가능"],
  ["유효", "유효"],
  ["만료 임박", "만료 임박"],
  ["만료", "만료"],
  ["all", "전체"],
];

export const emptyRecordFilter = (): RecordFilterState => ({
  status: "usable",
  maker: "",
  material: "",
  model: "",
  q: "",
});

const squash = (t: string) => t.toLowerCase().replace(/\s/g, "");
const allText = (r: PreciseRecord) =>
  [
    r.record_no,
    r.factory_code,
    r.factory_name,
    r.factory_address,
    ...r.products,
    ...r.product_names,
    ...r.materials,
    r.memo,
  ].join(" ");

const makerOf = (r: PreciseRecord) =>
  (r.factory_name || r.factory_code || "").trim();

/** 고르기 목록(가나다 순): 실적에 있는 제조사·재질(재질 하나씩)·모델 */
export function recordOptions(records: PreciseRecord[]): {
  maker: string[];
  material: string[];
  model: string[];
} {
  const uniq = (xs: string[]) =>
    [...new Set(xs.map((x) => x.trim()).filter(Boolean))].sort((a, b) =>
      a.localeCompare(b, "ko"),
    );
  return {
    maker: uniq(records.map(makerOf)),
    material: uniq(records.flatMap((r) => r.materials)),
    model: uniq(records.flatMap((r) => r.products)),
  };
}

export function passesRecord(r: PreciseRecord, f: RecordFilterState): boolean {
  const s = f.status;
  if (s === "usable" && r.status !== "유효" && r.status !== "만료 임박")
    return false;
  if (s !== "usable" && s !== "all" && r.status !== s) return false;
  if (f.maker && makerOf(r) !== f.maker) return false;
  if (f.material && !r.materials.some((m) => m.trim() === f.material))
    return false;
  if (f.model && !r.products.some((m) => m.trim() === f.model)) return false;
  return !f.q.trim() || squash(allText(r)).includes(squash(f.q));
}

const box = {
  padding: space.xs,
  fontSize: font.sm,
  border: `1px solid ${colors.border}`,
  borderRadius: 6,
  maxWidth: 200,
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
  options?: { maker: string[]; material: string[]; model: string[] };
}) {
  const set = (patch: Partial<RecordFilterState>) =>
    onChange({ ...value, ...patch });
  return (
    <div
      style={{
        display: "flex",
        gap: space.xs,
        alignItems: "center",
        flexWrap: "wrap",
      }}
    >
      <select
        aria-label="상태"
        title="사용 가능 = 유효·만료 임박"
        value={value.status}
        onChange={(e) => set({ status: e.target.value as RecStatus })}
        style={{ ...box, fontWeight: value.status === "usable" ? 400 : 700 }}
      >
        {STATUS.map(([k, l]) => (
          <option key={k} value={k}>
            {l}
          </option>
        ))}
      </select>
      {options &&
        (
          [
            ["maker", "제조사"],
            ["material", "재질"],
            ["model", "모델"],
          ] as const
        ).map(([k, label]) => (
          <select
            key={k}
            aria-label={`${label} 고르기`}
            value={value[k]}
            onChange={(e) => set({ [k]: e.target.value })}
            style={{ ...box, fontWeight: value[k] ? 700 : 400 }}
          >
            <option value="">{label}: 전체</option>
            {options[k].map((o) => (
              <option key={o} value={o}>
                {o}
              </option>
            ))}
          </select>
        ))}
      <input
        type="search"
        placeholder="찾을 글자(모든 칸)"
        aria-label="찾을 글자"
        title="실적번호·제조업소·모델·품명·재질·메모에서 찾기"
        value={value.q}
        onChange={(e) => set({ q: e.target.value })}
        style={{ ...box, width: 150 }}
      />
      <span style={{ fontSize: font.sm, color: colors.muted }}>
        {shown} / {total}건
      </span>
    </div>
  );
}
