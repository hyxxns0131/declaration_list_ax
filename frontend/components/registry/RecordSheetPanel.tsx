"use client";
// 정밀검사 실적을 엑셀처럼(HS 요청 12/07): 만료 알림 첫 화면 '정밀검사 실적 자세히'와 사이드바 › 실적 관리가 같이 쓴다. 담당: KHS
// - 머리글 포함 복사(엑셀에 그대로 붙여 넣기) · 엑셀 내려받기 · 구글 드라이브 '실적관리_{화주}사' 시트 자동 반영(열 때·고친 뒤 3초)
import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import { RecordGrid, toTsv } from "@/components/registry/RecordGrid";
import { Button } from "@/components/ui/Button";
import { StatCard, StatGrid } from "@/components/ui/Card";
import { EmptyState, ErrorLine, Notice, Skeleton } from "@/components/ui/StateBox";
import { colors, font, space } from "@/components/ui/tokens";
import {
  downloadRecordXlsx,
  getRecordTable,
  saveRecordCells,
  syncRecordSheet,
  type RecordCell,
  type RecordSheetOut,
  type RecordTableOut,
} from "@/lib/api/registry";
import { REGISTRY } from "@/lib/text/registry";

const S = REGISTRY.recordSheet;
const SYNC_DELAY_MS = 3000;

export function RecordSheetPanel({
  shipperId,
  reloadKey = 0,
  onChanged,
}: {
  shipperId: string;
  reloadKey?: number;
  /** 실적을 고친 뒤(첫 화면: 모델별 수입신고서 다시 읽기) */
  onChanged?: () => void;
}) {
  const [table, setTable] = useState<RecordTableOut | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [q, setQ] = useState("");
  const [msg, setMsg] = useState("");
  const [sheet, setSheet] = useState<RecordSheetOut | null>(null);
  const [sheetBusy, setSheetBusy] = useState(false);
  const timer = useRef<number | null>(null);

  const load = useCallback(() => {
    if (!shipperId) return;
    setError(null);
    getRecordTable(shipperId).then(setTable).catch(setError);
  }, [shipperId]);

  const sync = useCallback(() => {
    if (!shipperId) return;
    setSheetBusy(true);
    syncRecordSheet(shipperId)
      .then(setSheet)
      .catch(() => setSheet({ ok: false, reason: "서버 오류" }))
      .finally(() => setSheetBusy(false));
  }, [shipperId]);

  const syncLater = useCallback(() => {
    if (timer.current) window.clearTimeout(timer.current);
    timer.current = window.setTimeout(sync, SYNC_DELAY_MS);
  }, [sync]);

  useEffect(() => {
    setTable(null);
    setSheet(null);
    load();
    sync(); // 열 때 한 번(값이 그대로면 시트를 다시 쓰지 않음)
    return () => {
      if (timer.current) window.clearTimeout(timer.current);
    };
  }, [load, sync, reloadKey]);

  const rows = useMemo(() => {
    if (!table) return [];
    const t = q.trim().toLowerCase();
    return t ? table.rows.filter((r) => r.values.join(" ").toLowerCase().includes(t)) : table.rows;
  }, [table, q]);

  const onSave = async (cells: RecordCell[], before: RecordCell[]) => {
    setMsg(S.saving);
    try {
      const out = await saveRecordCells(shipperId, cells);
      setMsg(before.length ? S.saved(out.saved) : `${S.undone} · ${S.saved(out.saved)}`);
      load();
      syncLater();
      onChanged?.();
    } catch (e) {
      setMsg("");
      setError(e);
      load();
    }
  };

  const copyAll = async () => {
    if (!table) return;
    try {
      await navigator.clipboard.writeText(toTsv([table.columns, ...rows.map((r) => r.values)]));
      setMsg(S.copied(rows.length));
    } catch {
      setMsg(S.copyFail);
    }
  };

  const download = async () => {
    try {
      await downloadRecordXlsx(shipperId, S.file(shipperId));
    } catch (e) {
      setError(e);
    }
  };

  const sheetLine = sheetBusy
    ? S.sheetSyncing
    : !sheet
      ? ""
      : !sheet.ok
        ? S.sheetFail(sheet.reason ?? "")
        : sheet.unchanged
          ? S.sheetSame(sheet.at ?? "")
          : S.sheetDone(sheet.at ?? "");

  const count = (st: string) => (table ? table.rows.filter((r) => r.status === st).length : null);

  return (
    <div>
      <StatGrid>
        <StatCard label={REGISTRY.stats.all} value={table?.rows.length ?? null} tone="info" />
        <StatCard label={REGISTRY.stats.valid} value={count("유효")} tone="ok" />
        <StatCard label={REGISTRY.stats.soon} value={count("만료 임박")} tone="warn" />
        <StatCard label={REGISTRY.stats.expired} value={count("만료")} tone="neutral" />
      </StatGrid>
      <div style={{ display: "flex", gap: space.sm, alignItems: "center", flexWrap: "wrap", margin: `${space.sm}px 0` }}>
        <input
          value={q}
          onChange={(e) => setQ(e.target.value)}
          placeholder={S.search}
          aria-label={S.search}
          style={{ padding: `${space.xs}px ${space.sm}px`, border: `1px solid ${colors.border}`, borderRadius: 6, minWidth: 200 }}
        />
        {table && <span style={{ fontSize: font.sm, color: colors.muted }}>{S.shown(rows.length, table.rows.length)}</span>}
        <span style={{ marginLeft: "auto", display: "flex", gap: space.xs }}>
          <Button small disabled={!table?.rows.length} onClick={copyAll}>
            {S.copy}
          </Button>
          <Button small variant="primary" disabled={!table?.rows.length} onClick={download}>
            {S.download}
          </Button>
        </span>
      </div>
      <div style={{ fontSize: font.sm, color: sheet && !sheet.ok ? colors.needInputText : colors.muted, marginBottom: space.xs }} role="status">
        {sheetLine}
        {sheet?.ok && sheet.url && (
          <>
            {" · "}
            <a href={sheet.url} target="_blank" rel="noopener noreferrer" style={{ color: colors.brand }}>
              {S.sheetOpen}
            </a>
          </>
        )}
      </div>
      <p style={{ margin: `0 0 ${space.sm}px`, fontSize: font.sm, color: colors.muted }}>{S.help}</p>
      {msg && <Notice>{msg}</Notice>}
      {error !== null && <ErrorLine error={error} onRetry={load} />}
      {table === null && error === null && <Skeleton lines={5} />}
      {table && table.rows.length === 0 && <EmptyState text={REGISTRY.empty} />}
      {table && table.rows.length > 0 && (
        <RecordGrid table={table} rows={rows} onSave={onSave} onReadonly={(c) => setMsg(S.readonly(c.join(", ")))} />
      )}
    </div>
  );
}
