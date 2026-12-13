"use client";
// 정밀검사 실적 자세히(예전 탭 2 실적 현황 본문을 옮김, 12/06 탭 간소화): 숫자 카드 4개 · 거르기 · 실적 표 · 모델별 수입신고서(접힘).
// 동작은 그대로. 만료 알림 화면 아래 오른쪽에 둔다. 담당: KHS(12/04까지 YHS) · LSY
// 12/07 HS 요청: 숫자는 카드 대신 한 줄(전체·유효·만료), 표는 실적번호·상태 + [자세히 보기](RecordTable).
//   엑셀식 표·복사·엑셀·구글 시트는 사이드바 › 실적 관리(RecordSheetPanel)에만 둔다.
import { useCallback, useEffect, useMemo, useState } from "react";

import { DeclOverview } from "@/components/registry/DeclOverview";
import { RecordFilter, emptyRecordFilter, passesRecord, recordOptions } from "@/components/registry/RecordFilter";
import type { RecordFilterState } from "@/components/registry/RecordFilter";
import { RecordTable } from "@/components/registry/RecordTable";
import { EmptyState, ErrorLine, Skeleton } from "@/components/ui/StateBox";
import { colors, font, space } from "@/components/ui/tokens";
import { getRecords } from "@/lib/api/registry";
import { REGISTRY } from "@/lib/text/registry";
import type { PreciseRecord } from "@/lib/types/registry";

export function RecordsPanel({ shipperId, reloadKey }: { shipperId: string; reloadKey: number }) {
  const [filter, setFilter] = useState<RecordFilterState>(emptyRecordFilter);
  const [error, setError] = useState<unknown>(null);
  const [all, setAll] = useState<PreciseRecord[] | null>(null);
  const [changedKey, setChangedKey] = useState(0);

  const load = useCallback(() => {
    if (!shipperId) return;
    setError(null);
    getRecords({ shipperId, status: "" }).then(setAll).catch(setError);
  }, [shipperId]);
  useEffect(() => {
    setAll(null);
    load();
  }, [load, reloadKey]);

  const records = useMemo(() => (all ? all.filter((r) => passesRecord(r, filter)) : null), [all, filter]);
  const count = (st: string) => (all ? all.filter((r) => r.status === st).length : null);
  const changed = () => {
    load();
    setChangedKey((k) => k + 1);
  };

  return (
    <div>
      <div style={{ display: "flex", gap: space.md, alignItems: "baseline", flexWrap: "wrap", fontSize: font.sm, color: colors.muted, margin: `0 0 ${space.sm}px` }}>
        {[
          { label: REGISTRY.stats.all, value: all?.length ?? null, color: colors.primary },
          { label: REGISTRY.stats.valid, value: count("유효"), color: colors.ok },
          { label: REGISTRY.stats.expired, value: count("만료"), color: colors.expired },
        ].map((x) => (
          <span key={x.label}>
            {x.label} <b style={{ fontSize: font.md, color: x.color }}>{x.value ?? "…"}</b>
          </span>
        ))}
      </div>
      <div style={{ display: "flex", gap: space.sm, alignItems: "center", flexWrap: "wrap", margin: `${space.sm}px 0` }}>
        <RecordFilter
          value={filter}
          onChange={setFilter}
          shown={records?.length ?? 0}
          total={all?.length ?? 0}
          options={all ? recordOptions(all) : undefined}
        />
      </div>
      {error !== null && <ErrorLine error={error} onRetry={load} />}
      {records === null && error === null && <Skeleton lines={4} />}
      {records && records.length === 0 && <EmptyState text={REGISTRY.empty} />}
      {records && records.length > 0 && (
        <div style={{ overflowX: "auto" }}>
          <RecordTable records={records} onChanged={changed} />
        </div>
      )}
      {/* 모델별 수입신고서(모델-실적 확정·취소)는 접어 둔다(12/06 결정 ④ 추천안) */}
      <details style={{ marginTop: space.sm }}>
        <summary style={{ cursor: "pointer", color: colors.primary, fontSize: font.sm, fontWeight: 600 }}>
          {REGISTRY.declOverviewToggle}
        </summary>
        <DeclOverview shipperId={shipperId} reloadKey={reloadKey + changedKey} />
      </details>
    </div>
  );
}
