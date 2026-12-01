"use client";
// 탭 5. 품목사항 엑셀 (DESIGN 5-1, HS 요청 11/26: 판단 탭에서 분리). 담당: LSY (품목사항 로직 a3_judge/item_sheet)
// - 신고건마다 품목사항: 최종 확인 표의 신고건 첫 칸 ⇩ (12/01, 신고건별 만들기 카드 대신)
// - [신고용: 신고건별 ZIP]: 검사를 통과한 모든 신고건 → ZIP(신고건마다 xlsx + 검토용 전체 + 제외됨.txt)
// - [검토용 전체 엑셀]: 시트 1장, 신고건 사이 빈 행, 막힌 건도 이유와 함께(신고용 아님, 시연 피드백 11/27)
// - (12/01 버튼 줄이기) 신고건마다 [구글 시트로]는 뺌 — 검역이력 시트가 자동 반영되고 유니패스에는 엑셀을 올림
// - [같은 품목끼리 내려받기]: 재질·제조업소·품목·실적번호로 묶어 고른 묶음만 ZIP. 신고건을 합치지는 않는다
// - 12/01 팀 결정: 맨 위에 '최종 확인·수정' 표(검역이력 행 전체, 칸에서 바로 고침) → 결과물 드라이브 시트 자동 반영
import { WithDownload } from "@/components/judge/DownloadIcon";
import { useCallback, useEffect, useState } from "react";

import { FinalEditTable } from "@/components/judge/FinalEditTable";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { Card, PageHeader } from "@/components/ui/Card";
import { EmptyState, ErrorLine, Skeleton } from "@/components/ui/StateBox";
import { colors, font, space } from "@/components/ui/tokens";
import { getColumns, getHistory } from "@/lib/api/history";
import { createItemBulk, createItemGoogleSheets, downloadItemBulk, downloadItemReview, getDeclarations, getItemGroups } from "@/lib/api/judge";
import { useShipper } from "@/lib/hooks/useShipper";
import { T } from "@/lib/text/common";
import { JUDGE } from "@/lib/text/judge";
import type { Declaration, HistoryRow } from "@/lib/types/history";
import type { ItemBulkOut, ItemGroup, ItemGroupBasis } from "@/lib/types/judge";

const P = JUDGE.page;
const I = JUDGE.itemSheetPage;
const BASES: ItemGroupBasis[] = ["material", "factory", "product", "record"];

export default function ItemSheetPage() {
  const { shipperId, shipperName, error: shipperError } = useShipper();
  const [decls, setDecls] = useState<Declaration[] | null>(null);
  const [basis, setBasis] = useState<ItemGroupBasis>("material");
  const [groups, setGroups] = useState<ItemGroup[] | null>(null);
  const [picked, setPicked] = useState<Set<string>>(new Set());
  const [busy, setBusy] = useState(false);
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

  useEffect(() => {
    if (!shipperId) return;
    setGroups(null);
    setPicked(new Set());
    getItemGroups(shipperId, basis).then(setGroups).catch(setError);
  }, [shipperId, basis]);

  const run = async (opts: Parameters<typeof createItemBulk>[1]) => {
    setBusy(true);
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
    }
  };

  const review = async () => {
    setBusy(true);
    setError(null);
    try {
      await downloadItemReview(shipperId, I.reviewFile(shipperId));
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  };

  const toggle = (key: string, on: boolean) => {
    const next = new Set(picked);
    if (on) next.add(key);
    else next.delete(key);
    setPicked(next);
  };

  return (
    <div>
      <PageHeader
        title={I.title}
        sub={I.sub}
        actions={
          <>
            <span style={{ fontSize: font.sm, color: colors.muted }}>
              {T.shipperPick.current}: {shipperName}
            </span>
            <Button disabled={!shipperId || busy || !decls?.length} onClick={review} title={I.reviewHint}>
              <WithDownload>{I.review}</WithDownload>
            </Button>
            <Button variant="primary" disabled={!shipperId || busy || !decls?.length} onClick={() => run({})} title={I.allHint}>
              <WithDownload>{busy ? I.making : I.all}</WithDownload>
            </Button>
          </>
        }
      />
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

      <Card>
        {/* 버튼 줄이기(12/01): 자주 안 쓰는 '같은 품목끼리'는 접어 둔다 */}
        <details>
        <summary style={{ cursor: "pointer", fontWeight: 700 }}>{I.byGroup}</summary>
        <div style={{ display: "flex", alignItems: "center", gap: space.sm, flexWrap: "wrap", margin: `${space.sm}px 0` }}>
          <span style={{ fontSize: font.sm }}>{I.basis}</span>
          {BASES.map((b) => (
            <Badge key={b} tone={b === basis ? "info" : "neutral"} active={b === basis} onClick={() => setBasis(b)}>
              {I.bases[b]}
            </Badge>
          ))}
          <Button
            style={{ marginLeft: "auto" }}
            disabled={!picked.size || busy}
            onClick={() => run({ groupBy: basis, groups: [...picked] })}
          >
            <WithDownload>{busy ? I.making : I.downloadGroups(picked.size)}</WithDownload>
          </Button>
        </div>
        {groups === null && <Skeleton lines={2} />}
        {groups && groups.length === 0 && <EmptyState text={P.empty} />}
        {groups && groups.length > 0 && (
          <div style={{ display: "flex", flexWrap: "wrap", gap: space.sm }}>
            {groups.map((g) => (
              <label
                key={g.key}
                style={{
                  display: "flex",
                  gap: space.sm,
                  alignItems: "flex-start",
                  background: picked.has(g.key) ? colors.primarySoft : colors.bg,
                  border: `1px solid ${picked.has(g.key) ? colors.brand : colors.line}`,
                  borderRadius: 10,
                  padding: `${space.sm}px ${space.md - 4}px`,
                  cursor: "pointer",
                  minWidth: 200,
                }}
              >
                <input type="checkbox" checked={picked.has(g.key)} onChange={(e) => toggle(g.key, e.target.checked)} />
                <span>
                  <strong>{g.label}</strong>
                  <div style={{ fontSize: font.sm, color: colors.muted }}>{I.groupCount(g.count, g.numbers)}</div>
                </span>
              </label>
            ))}
          </div>
        )}
        <p style={{ margin: `${space.sm}px 0 0`, fontSize: font.sm, color: colors.muted }}>{I.groupNote}</p>
        </details>
      </Card>

      <Card title={JUDGE.finalEdit.title}>
        <p style={{ margin: `0 0 ${space.sm}px`, fontSize: font.sm, color: colors.muted }}>{JUDGE.finalEdit.sub}</p>
        {rows === null || decls === null || cols.length === 0 ? (
          <Skeleton lines={3} />
        ) : rows.length === 0 ? (
          <EmptyState text={P.empty} />
        ) : (
          <FinalEditTable shipperId={shipperId} rows={rows} decls={decls} columns={cols} />
        )}
      </Card>

    </div>
  );
}
