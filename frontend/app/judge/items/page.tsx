"use client";
// 탭 4 › 품목사항(12/03 회의): 검역이력에서 체크한 같은 신고건 행만 유니패스 품목사항 양식(15칸)으로 모아 보기·복사·내려받기. 담당: LSY
// 고른 행은 주소(?rows=)에 담는다 — 정적 화면이라 서버 없이, 새로고침해도 같은 행.
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";

import { ItemSheetButton } from "@/components/judge/ItemSheetButton";
import { ItemSheetPanel } from "@/components/judge/ItemSheetPanel";
import { scheduleHistorySync } from "@/components/judge/historySync";
import { createItemGoogleSheet } from "@/lib/api/judge";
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
  const [decl, setDecl] = useState("");
  const [sheet, setSheet] = useState<{ text: string; url?: string } | null>(null);
  useEffect(() => {
    const q = new URLSearchParams(window.location.search);
    setIds((q.get("rows") ?? "").split(",").map((x) => x.trim()).filter(Boolean));
    setDecl(q.get("decl") ?? "");
  }, []);
  // 화면이 열리면 고른 행으로 구글 시트를 자동으로 만든다(같은 신고건은 덮어씀, 12/04). 실패해도 화면은 그대로
  useEffect(() => {
    if (!shipperId || !decl || !ids || ids.length === 0) return;
    let alive = true;
    setSheet({ text: JUDGE.itemSheetPage.sheetMaking });
    createItemGoogleSheet(shipperId, decl, ids)
      .then((g) => {
        if (!alive) return;
        setSheet(
          g.ok
            ? { text: JUDGE.itemSheetPage.googleDone(g.title ?? ""), url: g.url ?? undefined }
            : { text: JUDGE.itemSheetPage.googleFail(g.reason ?? "") },
        );
      })
      .catch(() => alive && setSheet({ text: JUDGE.itemSheetPage.googleFail("") }));
    return () => {
      alive = false;
    };
  }, [shipperId, decl, ids]);
  const onRowChanged = useCallback(() => {
    if (shipperId) scheduleHistorySync(shipperId);
  }, [shipperId]);

  return (
    <div style={{ display: "grid", gap: space.md }}>
      <PageHeader title={I.title} sub={I.sub} />
      {/* 만들기 버튼을 화면 오른쪽 끝이 아니라 제목 바로 아래 왼쪽에(가깝게, 12/05 LSY) */}
      <div style={{ display: "flex", alignItems: "center", gap: space.md, flexWrap: "wrap" }}>
        {ids && ids.length > 0 && shipperId && (
          <ItemSheetButton shipperId={shipperId} selectedRowIds={ids} onCreated={noop} lazy />
        )}
        <Link href="/judge/item-sheet/" style={{ fontSize: font.sm }}>
          {I.back}
        </Link>
      </div>
      {sheet && (
        <p style={{ margin: 0, fontSize: font.sm, color: colors.muted }}>
          {sheet.text}{" "}
          {sheet.url && (
            <a href={sheet.url} target="_blank" rel="noreferrer">
              {I.openSheet}
            </a>
          )}
        </p>
      )}
      {ids === null ? null : ids.length === 0 ? (
        <p style={{ color: colors.muted, margin: 0 }}>{I.empty}</p>
      ) : (
        <ItemSheetPanel key={ids.join(",")} title={I.picked(ids.length)} rowIds={ids} onRowChanged={onRowChanged} onClose={() => router.push("/judge/item-sheet/")} />
      )}
    </div>
  );
}
