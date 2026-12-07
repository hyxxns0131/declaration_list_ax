"use client";
// 정밀검사 실적 자세히(만료 알림 첫 화면 아래 오른쪽). 12/07 HS 요청: 엑셀처럼 고치기·머리글 포함 복사·엑셀 내려받기·구글 시트 자동 반영
// → 사이드바 › 실적 관리와 같은 부품(RecordSheetPanel). 모델별 수입신고서는 접어 둔다. 담당: KHS · LSY(DeclOverview)
import { useState } from "react";

import { DeclOverview } from "@/components/registry/DeclOverview";
import { RecordSheetPanel } from "@/components/registry/RecordSheetPanel";
import { colors, font, space } from "@/components/ui/tokens";
import { REGISTRY } from "@/lib/text/registry";

export function RecordsPanel({ shipperId, reloadKey }: { shipperId: string; reloadKey: number }) {
  const [changedKey, setChangedKey] = useState(0);
  return (
    <div>
      <RecordSheetPanel shipperId={shipperId} reloadKey={reloadKey} onChanged={() => setChangedKey((k) => k + 1)} />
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
