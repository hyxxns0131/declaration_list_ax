"use client";
// 품목사항 내려받기 화면 — 탭 4 › 품목사항 내려받기(/judge/item-sheet/)에서 쓴다. 담당: LSY (품목사항 로직 a3_judge/item_sheet)
// 12/02 PM: 위쪽 탭 목록에서 '5. 품목사항 엑셀'을 뺌 → 화면을 app/item-sheet에서 이 부품으로 옮김(옛 /item-sheet/는 이리로 보냄)
// - 맨 위 '최종 확인' 표(검역이력 행 전체, 칸에서 바로 고침) → 결과물 드라이브 검역이력 시트 자동 반영
// - 신고건마다 품목사항: 최종 확인 표의 신고건 첫 칸 내려받기 아이콘
// - [신고용: 신고건별 ZIP]: 검사를 통과한 모든 신고건 → ZIP(신고건마다 xlsx + 검토용 전체 + 제외됨.txt)
// - [검토용 전체 엑셀]: 시트 1장, 신고건 사이 빈 행, 막힌 건도 이유와 함께(신고용 아님)
// - [같은 품목끼리 내려받기](접어 둠): 재질·제조업소·품목·실적번호로 묶어 고른 묶음만 ZIP. 신고건을 합치지는 않는다
import { DownloadIcon } from "@/components/judge/DownloadIcon";
import { useCallback, useEffect, useState } from "react";

import { FinalEditTable } from "@/components/judge/FinalEditTable";
import { SheetDeletedRows } from "@/components/judge/SheetDeletedRows";
import { Button } from "@/components/ui/Button";
import { Card, PageHeader } from "@/components/ui/Card";
import { EmptyState, ErrorLine, Skeleton } from "@/components/ui/StateBox";
import { colors, font, space } from "@/components/ui/tokens";
import { getColumns, getHistory } from "@/lib/api/history";
import { createItemBulk, createItemGoogleSheets, downloadItemBulk, downloadHistoryXlsx, getDeclarations } from "@/lib/api/judge";
import { useShipper } from "@/lib/hooks/useShipper";
import { T } from "@/lib/text/common";
import { JUDGE } from "@/lib/text/judge";
import type { Declaration, HistoryRow } from "@/lib/types/history";
import type { ItemBulkOut } from "@/lib/types/judge";

const P = JUDGE.page;
const I = JUDGE.itemSheetPage;

/**
 * embedded: 다른 탭(12/03 PM 계획 '검역 신고 작성' ③ 검토 및 다운로드)에 끼울 때 — 페이지 제목·설명·지금 화주 글자를 빼고
 * 버튼 줄만 보인다. 화주는 사이드바에서 고른 공용 값(useShipper)을 그대로 쓴다.
 */
export function ItemSheetView({ embedded = false }: { embedded?: boolean } = {}) {
  const { shipperId, shipperName, error: shipperError } = useShipper();
  const [decls, setDecls] = useState<Declaration[] | null>(null);
  const [busy, setBusy] = useState(false);
  // 어느 버튼이 받는 중인지(표시용). 중복 방지는 그대로 busy 하나로 두 버튼을 함께 막는다
  const [pending, setPending] = useState<"review" | "zip" | null>(null);
  const [result, setResult] = useState<ItemBulkOut | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [rows, setRows] = useState<HistoryRow[] | null>(null);
  const [sheetNote, setSheetNote] = useState("");
  const [cols, setCols] = useState<string[]>([]);

  const load = useCallback(() => {
    if (!shipperId) return;
    setError(null);
    getDeclarations(shipperId).then(setDecls).catch(setError);
    getHistory(shipperId).then(setRows).catch(setError);
    getColumns(shipperId)
      .then((c) => {
        const show = c.columns.filter((x) => !c.hidden.includes(x));
        const i = show.findIndex((x) => x.startsWith("재질 ("));
        // 색상 칸은 화주와 상관없이 늘 보여 준다(B사 검역이력 시트 모양, 12/01). 값이 없으면 빈 칸
        if (i >= 0 && !show.includes(c.color_column)) show.splice(i + 1, 0, c.color_column);
        setCols(show);
      })
      .catch(setError);
  }, [shipperId]);

  useEffect(() => {
    setDecls(null);
    load();
  }, [load]);


  const run = async (opts: Parameters<typeof createItemBulk>[1]) => {
    setBusy(true);
    setPending("zip");
    setError(null);
    setResult(null);
    try {
      const out = await createItemBulk(shipperId, opts);
      setResult(out);
      await downloadItemBulk(out.file_id, out.filename);
      // 엑셀을 받은 뒤 들어간 신고건마다 드라이브 품목사항 시트도(같은 신고건은 덮어씀, 12/01). 엑셀 받기는 기다리지 않는다
      if (out.included.length) {
        setSheetNote(I.sheetMaking);
        createItemGoogleSheets(shipperId, out.included.map((x) => x.declaration_id))
          .then((g) => setSheetNote(g.made === 0 && g.failed.length ? I.googleFail(g.failed[0].reason) : I.sheetsBulk(g.made, g.failed.length)))
          .catch(() => setSheetNote(I.googleFail("")));
      }
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
      setPending(null);
    }
  };

  const review = async () => {
    setBusy(true);
    setPending("review");
    setError(null);
    try {
      await downloadHistoryXlsx(shipperId, I.reviewFile(shipperId));
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
      setPending(null);
    }
  };


  return (
    <div>
      {(() => {
        const actions = (
          <>
            {!embedded && (
              <span style={{ fontSize: font.sm, color: colors.muted }}>
                {T.shipperPick.current}: {shipperName}
              </span>
            )}
            <Button variant="soft" className="btn-download-pill" aria-busy={pending === "review"} style={PILL} disabled={!shipperId || busy || !decls?.length} onClick={review} title={I.reviewHint}>
              <PillIcon loading={pending === "review"} />
              {I.review}
            </Button>
            <Button variant="soft" className="btn-download-pill" aria-busy={pending === "zip"} style={PILL} disabled={!shipperId || busy || !decls?.length} onClick={() => run({})} title={I.allHint}>
              <PillIcon loading={pending === "zip"} />
              {pending === "zip" ? I.making : I.all}
            </Button>
          </>
        );
        return embedded ? (
          <div style={{ display: "flex", gap: space.xs, justifyContent: "flex-end", flexWrap: "wrap", marginBottom: space.sm }}>{actions}</div>
        ) : (
          <PageHeader title={I.title} sub={I.sub} actions={actions} />
        );
      })()}
      {(shipperError ?? error) !== null && <ErrorLine error={shipperError ?? error} onRetry={load} />}

      {/* 내려받은 결과는 한 줄로(12/01: 카드가 자리를 많이 차지함). 제외된 신고건이 있을 때만 이유 목록 */}
      {result && (
        <div style={{ fontSize: font.sm, color: colors.muted, margin: `0 0 ${space.sm}px`, display: "grid", gap: 2 }} role="status">
          <div>
            ✓ {I.done(result.included.length, result.excluded.length)} · {result.filename}
            {sheetNote && ` · ${sheetNote}`}
          </div>
          {result.excluded.map((x) => (
            <div key={x.declaration_id} style={{ color: colors.needCheck }}>
              {I.excludedTitle} {P.group(x.number)}: {x.reasons.join(" / ")}
            </div>
          ))}
        </div>
      )}
      {!result && sheetNote && <div style={{ fontSize: font.sm, color: colors.muted, margin: `0 0 ${space.sm}px` }}>{sheetNote}</div>}

      {/* '같은 품목끼리 내려받기'는 화면에서 뺌(12/03, 신고건별 ⬇·체크 → 품목사항·신고용 ZIP과 겹침). API는 남김 */}

      <Card title={JUDGE.finalEdit.title}>
        <p style={{ margin: `0 0 ${space.sm}px`, fontSize: font.sm, color: colors.muted }}>{JUDGE.finalEdit.sub}</p>
        {rows === null || decls === null || cols.length === 0 ? (
          <Skeleton lines={3} />
        ) : rows.length === 0 ? (
          <EmptyState text={P.empty} />
        ) : (
          <FinalEditTable shipperId={shipperId} rows={rows} decls={decls} columns={cols} onGroupsChanged={load} />
        )}
        <SheetDeletedRows shipperId={shipperId} onRestored={load} />
      </Card>

    </div>
  );
}

// 내려받기 버튼 2개(HS 12/10): 흰 캡슐·연회색 테두리·남색 글자(시안). 색·그림자·마우스·포커스·비활성은 globals.css .btn-download-pill(이 두 버튼만)
const PILL = { display: "inline-flex", alignItems: "center", gap: 8, minHeight: 38, padding: "0 18px", borderRadius: 999, color: "#1f2b46", opacity: 1 } as const;

/** 받는 중이면 도는 원, 아니면 내려받기 화살표(16px) */
function PillIcon({ loading }: { loading: boolean }) {
  return loading ? <span className="btn-pill-spinner" aria-hidden="true" /> : <DownloadIcon size={16} />;
}
