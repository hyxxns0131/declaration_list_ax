"use client";
// 탭 4 › 품목사항(12/03 회의): 검역이력에서 체크한 같은 신고건 행만 유니패스 품목사항 양식(15칸)으로 모아 보기·복사·내려받기. 담당: LSY
// 고른 행은 주소(?rows=)에 담는다 — 정적 화면이라 서버 없이, 새로고침해도 같은 행.
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";

import { Button } from "@/components/ui/Button";
import { ItemSheetButton } from "@/components/judge/ItemSheetButton";
import { ACTION_BORDER, ItemSheetPanel } from "@/components/judge/ItemSheetPanel";
import { SavedItemSheets } from "@/components/judge/SavedItemSheets";
import { scheduleHistorySync } from "@/components/judge/historySync";
import { createItemGoogleSheet, saveItemSheet } from "@/lib/api/judge";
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
  const [savedKey, setSavedKey] = useState(0);
  // 열면 이전 품목사항 목록에 저장(같은 신고건·같은 행이면 시각만 바뀜, 12/07)
  useEffect(() => {
    if (!shipperId || !decl || !ids || ids.length === 0) return;
    saveItemSheet(shipperId, decl, ids)
      .then(() => setSavedKey((k) => k + 1))
      .catch(() => undefined);
  }, [shipperId, decl, ids]);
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
      <PageHeader title={I.titleOf(shipperId)} />
      <Link href="/judge/item-sheet/" style={{ fontSize: font.sm }}>
        {I.back}
      </Link>
      {sheet?.text && <p style={{ margin: 0, fontSize: font.sm, color: colors.muted }}>{sheet.text}</p>}
      {ids === null ? null : ids.length === 0 ? (
        <p style={{ color: colors.muted, margin: 0 }}>{I.empty}</p>
      ) : (
        <ItemSheetPanel key={ids.join(",")} title={I.picked(ids.length)} rowIds={ids} onRowChanged={onRowChanged} onClose={() => router.push("/judge/item-sheet/")}
          // 버튼 3개를 한 줄에: 만들기(파랑) · 시트 열기 · 전체 복사(패널 안), 12/07 LSY 가독성
          actions={
            <>
              {shipperId && <ItemSheetButton shipperId={shipperId} selectedRowIds={ids} onCreated={noop} lazy />}
              {/* 자리를 늘 잡아 둔다 — 주소가 늦게 와도 버튼이 중간에 튀어나오지 않게(12/07) */}
              {sheet?.url ? (
                <a href={sheet.url} target="_blank" rel="noreferrer" style={{ textDecoration: "none" }}>
                  <Button style={{ borderColor: ACTION_BORDER }}>{I.openSheet}</Button>
                </a>
              ) : (
                <Button disabled style={{ borderColor: ACTION_BORDER }}>{I.openSheet}</Button>
              )}
            </>
          }
        />
      )}
      {shipperId && <SavedItemSheets shipperId={shipperId} reloadKey={savedKey} onRowChanged={onRowChanged} />}
    </div>
  );
}
