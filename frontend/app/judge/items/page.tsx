"use client";
// 탭 4 › 품목사항(12/03 회의): 검역이력에서 체크한 같은 신고건 행만 유니패스 품목사항 양식(15칸)으로 모아 보기·복사·내려받기. 담당: LSY
// 고른 행은 주소(?rows=)에 담는다 — 정적 화면이라 서버 없이, 새로고침해도 같은 행.
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";

import { ItemSheetButton } from "@/components/judge/ItemSheetButton";
import { ItemSheetPanel } from "@/components/judge/ItemSheetPanel";
import { scheduleHistorySync } from "@/components/judge/historySync";
import { PageHeader } from "@/components/ui/Card";
import { colors, font, space } from "@/components/ui/tokens";
import { useShipper } from "@/lib/hooks/useShipper";
import { JUDGE } from "@/lib/text/judge";

const I = JUDGE.itemsPage;
const noop = () => undefined;

export default function JudgeItemsPage() {
  const { shipperId } = useShipper();
  const router = useRouter();
  const [ids, setIds] = useState<string[] | null>(null);
  useEffect(() => {
    const raw = new URLSearchParams(window.location.search).get("rows") ?? "";
    setIds(raw.split(",").map((x) => x.trim()).filter(Boolean));
  }, []);
  const onRowChanged = useCallback(() => {
    if (shipperId) scheduleHistorySync(shipperId);
  }, [shipperId]);

  return (
    <div style={{ display: "grid", gap: space.md }}>
      <PageHeader
        title={I.title}
        sub={I.sub}
        actions={
          ids && ids.length > 0 && shipperId ? (
            <ItemSheetButton shipperId={shipperId} selectedRowIds={ids} onCreated={noop} lazy />
          ) : undefined
        }
      />
      <Link href="/judge/item-sheet/" style={{ fontSize: font.sm }}>
        {I.back}
      </Link>
      {ids === null ? null : ids.length === 0 ? (
        <p style={{ color: colors.muted, margin: 0 }}>{I.empty}</p>
      ) : (
        <ItemSheetPanel key={ids.join(",")} title={I.picked(ids.length)} rowIds={ids} onRowChanged={onRowChanged} onClose={() => router.push("/judge/item-sheet/")} />
      )}
    </div>
  );
}
