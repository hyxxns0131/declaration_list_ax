"use client";
// 탭 4. 재질·실적 판단 › 신고건 묶음 (DESIGN 5장). 부품 배치와 상태 연결만 한다 — 데이터는 judge·history API에서. 담당: LSY
// 11/30 피드백 A안: 탭 5(품목사항 엑셀) 기능을 여기에도 둔다(신고용 ZIP·검토용 전체·같은 품목끼리·구글 시트). 탭 5는 PM 확인 전까지 그대로
import { Fragment, useCallback, useEffect, useMemo, useState } from "react";

import { AppliedRules } from "@/components/judge/AppliedRules";
import { GoogleSheetButton, GoogleSheetNotice, ItemExportBar } from "@/components/judge/ItemExports";
import { ItemSheetButton } from "@/components/judge/ItemSheetButton";
import { DeclarationRowsTable } from "@/components/judge/DeclarationRowsTable";
import { JudgeDetailPanel } from "@/components/judge/JudgeDetailPanel";
import { useSheetGrid } from "@/components/judge/useSheetGrid";
import { JUDGE_COLUMNS, JudgeEvidence } from "@/components/judge/JudgeEvidence";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { Card, PageHeader } from "@/components/ui/Card";
import { ShipperSelect } from "@/components/ui/ShipperSelect";
import { EmptyState, ErrorLine, Notice, Skeleton } from "@/components/ui/StateBox";
import { colors, font, space } from "@/components/ui/tokens";
import { shippers as getShippers } from "@/lib/api/core";
import { getHistory } from "@/lib/api/history";
import { computeDeclarations, getDeclarations, rejudgeShipper } from "@/lib/api/judge";
import type { GoogleSheetOut } from "@/lib/api/judge";
import { fmtDate, shown } from "@/lib/format";
import { T } from "@/lib/text/common";
import { JUDGE } from "@/lib/text/judge";
import type { Shipper } from "@/lib/types/core";
import type { Declaration, HistoryRow } from "@/lib/types/history";
import { SHIPPER_KEY, rememberShipper } from "@/lib/hooks/useShipper";

const P = JUDGE.page;

// 확인할 행(시연 피드백 ④): 상태가 확인 필요·자료 추가 필요이거나 실적이 비었으면 표 맨 앞에 ⚠ + 옅은 빨강
function attention(row: HistoryRow): string {
  if (row.status === "승인") return "";
  const why: string[] = [];
  if (row.status === "확인 필요" || row.status === "자료 추가 필요") why.push(row.status);
  if (!String(shown(row.cells[JUDGE_COLUMNS.record]) ?? "")) why.push(P.noRecord);
  return why.join(" · ");
}

const th = { textAlign: "left", padding: space.xs, borderBottom: `1px solid ${colors.border}`, fontSize: font.sm } as const;
const td = { padding: space.xs, borderBottom: `1px solid ${colors.border}`, fontSize: font.md, verticalAlign: "top" } as const;

export default function JudgePage() {
  const [shippers, setShippers] = useState<Shipper[]>([]);
  const [shipperId, setShipperId] = useState("");
  const [decls, setDecls] = useState<Declaration[] | null>(null);
  const [rows, setRows] = useState<HistoryRow[]>([]);
  const [open, setOpen] = useState<Set<string>>(new Set());
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const [evidence, setEvidence] = useState<{ row: HistoryRow; column: string } | null>(null);
  // 행 체크박스는 '고르기'만 한다. 품목사항은 도구 줄의 별도 버튼으로 만든다(시연 피드백 11/27)
  const [picked, setPicked] = useState<Set<string>>(new Set());
  const [active, setActive] = useState<HistoryRow | null>(null);
  const [gOut, setGOut] = useState<GoogleSheetOut | null>(null);

  useEffect(() => {
    getShippers()
      .then((list) => {
        setShippers(list);
        const saved = window.localStorage.getItem(SHIPPER_KEY);
        setShipperId(list.find((s) => s.shipper_id === saved)?.shipper_id ?? list[0]?.shipper_id ?? "");
      })
      .catch(setError);
  }, []);

  const load = useCallback(async () => {
    if (!shipperId) return;
    setError(null);
    try {
      const [d, r] = await Promise.all([getDeclarations(shipperId), getHistory(shipperId)]);
      setDecls(d);
      setRows(r);
    } catch (e) {
      setError(e);
    }
  }, [shipperId]);

  useEffect(() => {
    setDecls(null);
    setOpen(new Set());
    setPicked(new Set());
    setActive(null);
    setMessage("");
    load();
    if (shipperId) rememberShipper(shipperId);
  }, [shipperId, load]);

  const byId = useMemo(() => new Map(rows.map((r) => [r.row_id, r])), [rows]);
  // 신고건 요약표도 엑셀처럼(칸 고르기·이동·Ctrl+C 복사). 펼친 행 표는 따로 동작(12/01)
  const sumValues = (decls ?? []).map((d, i) => [
    P.group(i + 1),
    d.key.vessel_key.replace(/^모선명:/, "") + (d.arrival_date ? ` (반입 ${fmtDate(d.arrival_date)})` : ""),
    d.key.factory_code,
    [d.key.material, d.key.color].filter(Boolean).join(" "),
    d.record_nos.join(", "),
    String(d.row_ids.length),
    d.warnings.join(" / "),
  ]);
  const sumGrid = useSheetGrid(sumValues);
  const cell = (r: number, c: number) => ({
    ...sumGrid.cellProps(r, c),
    style: {
      ...td,
      outline: "none",
      boxShadow: sumGrid.selected(r, c) ? `inset 0 0 0 2px ${colors.primary}` : "none",
      cursor: "cell",
    },
  });

  const recompute = async () => {
    setBusy(true);
    setMessage("");
    try {
      const d = await computeDeclarations(shipperId);
      setMessage(P.recomputed(d.length));
      await load();
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  };

  const rejudge = async () => {
    setBusy(true);
    setMessage("");
    try {
      const r = await rejudgeShipper(shipperId);
      setMessage(P.rejudged(r.rejudged));
      await load();
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  };

  const allRowIds = useMemo(() => (decls ?? []).flatMap((d) => d.row_ids), [decls]);
  // 화면(표) 순서를 지켜서 넘긴다 — 첫 행이 대표품목
  const pickedIds = useMemo(() => allRowIds.filter((id) => picked.has(id)), [allRowIds, picked]);
  const pick = (ids: string[], on: boolean) => {
    const next = new Set(picked);
    ids.forEach((id) => (on ? next.add(id) : next.delete(id)));
    setPicked(next);
  };
  const pickGroup = (d: Declaration) => {
    setPicked(new Set(d.row_ids));
    setOpen(new Set([...open, d.declaration_id]));
  };

  const toggle = (id: string) => {
    const next = new Set(open);
    if (next.has(id)) next.delete(id);
    else next.add(id);
    setOpen(next);
  };


  return (
    <div>
      <PageHeader
        title={P.title}
        sub={P.sub}
        actions={
          <>
            <ShipperSelect shippers={shippers} value={shipperId} onChange={setShipperId} />
            <Button variant="ghost" onClick={rejudge} disabled={!shipperId || busy} title={P.rejudgeTitle}>
              {P.rejudge}
            </Button>
            <Button onClick={recompute} disabled={!shipperId || busy}>
              ⟳ {busy ? P.recomputing : P.recompute}
            </Button>
          </>
        }
      />
      {shipperId && <AppliedRules shipperId={shipperId} />}
      {message && <Notice>{message}</Notice>}
      {error !== null && <ErrorLine error={error} onRetry={load} />}
      {!shipperId && <EmptyState text={T.pickShipper} />}
      {shipperId && decls === null && error === null && <Skeleton lines={4} />}
      {decls && decls.length === 0 && <EmptyState text={P.empty} />}

      {decls && decls.length > 0 && (
        <Card>
          <div
            style={{
              display: "flex",
              gap: space.sm,
              alignItems: "flex-start",
              justifyContent: "space-between",
              flexWrap: "wrap",
              marginBottom: space.sm,
            }}
          >
            <div style={{ display: "flex", gap: space.xs, alignItems: "center", flexWrap: "wrap" }}>
              <Button small onClick={() => setPicked(new Set(allRowIds))}>
                {P.selectAll}
              </Button>
              <Button small variant="ghost" onClick={() => setPicked(new Set())} disabled={!picked.size}>
                {P.clearAll}
              </Button>
              <span style={{ color: colors.muted, fontSize: font.sm }}>{P.pickedCount(pickedIds.length)}</span>
            </div>
            <div style={{ display: "grid", gap: space.xs, justifyItems: "end" }}>
              <ItemSheetButton
                shipperId={shipperId}
                selectedRowIds={pickedIds}
                onCreated={() => setPicked(new Set())}
                showReasons
              />
              {/* 탭 5 기능을 여기서도(피드백 11/30 A안) — 신고용 ZIP·검토용 전체·같은 품목끼리 */}
              <ItemExportBar shipperId={shipperId} />
            </div>
          </div>
          {gOut && <GoogleSheetNotice out={gOut} />}
        <table
          ref={sumGrid.ref}
          onKeyDown={sumGrid.onKeyDown}
          style={{ width: "100%", borderCollapse: "collapse" }}
          aria-label={P.sumGridLabel}
        >
          <thead>
            <tr>
              <th style={th} />
              <th style={th}>{P.cols.vessel}</th>
              <th style={th}>{P.cols.factory}</th>
              <th style={th}>{P.cols.material}</th>
              <th style={th}>{P.cols.records}</th>
              <th style={th}>{P.cols.rows}</th>
              <th style={th}>{P.cols.warnings}</th>
              <th style={th} />
            </tr>
          </thead>
          <tbody>
            {decls.map((d, i) => {
              const isOpen = open.has(d.declaration_id);
              const flagged = d.row_ids.filter((id) => {
                const r = byId.get(id);
                return r ? attention(r) : false;
              }).length;
              return (
                <Fragment key={d.declaration_id}>
                  <tr style={{ background: colors.bgSubtle }}>
                    <td {...cell(i, 0)}>
                      <Button small variant="ghost" onClick={() => toggle(d.declaration_id)}>
                        {isOpen ? "▾" : "▸"} {P.group(i + 1)}
                      </Button>
                      {flagged > 0 && (
                        <span title={P.flaggedRows(flagged)} style={{ color: colors.mismatch, fontWeight: 700, fontSize: font.sm }}>
                          ⚠ {flagged}
                        </span>
                      )}
                    </td>
                    <td {...cell(i, 1)}>
                      {d.key.vessel_key.replace(/^모선명:/, "") || "-"}
                      {d.arrival_date && (
                        <div style={{ color: colors.muted, fontSize: font.sm }}>반입 {fmtDate(d.arrival_date)}</div>
                      )}
                    </td>
                    <td {...cell(i, 2)}>{d.key.factory_code || "-"}</td>
                    <td {...cell(i, 3)}>
                      {d.key.material || "-"} {d.key.color && <Badge>{d.key.color}</Badge>}
                    </td>
                    <td {...cell(i, 4)}>{d.record_nos.join(", ") || <span style={{ color: colors.needCheck }}>{T.noData}</span>}</td>
                    <td {...cell(i, 5)}>{d.row_ids.length}</td>
                    <td {...cell(i, 6)}>
                      {d.warnings.map((w) => (
                        <Badge key={w} tone="needCheck" title={w}>
                          ? {w}
                        </Badge>
                      ))}
                    </td>
                    <td style={td}>
                      <div style={{ display: "flex", gap: space.xs, flexWrap: "wrap" }}>
                        <Button small onClick={() => pickGroup(d)}>
                          {P.pickGroup}
                        </Button>
                        <GoogleSheetButton
                          shipperId={shipperId}
                          declarationId={d.declaration_id}
                          onResult={(out, e) => {
                            setGOut(out);
                            if (e) setError(e);
                          }}
                        />
                      </div>
                    </td>
                  </tr>
                  {isOpen && (
                    <tr>
                      <td colSpan={8} style={{ padding: `${space.xs}px ${space.lg}px ${space.md}px` }}>
                        <DeclarationRowsTable
                          rows={d.row_ids.map((id) => byId.get(id)).filter((r): r is HistoryRow => !!r)}
                          picked={picked}
                          onPick={pick}
                          pickLabel={P.pickGroup}
                          activeId={active?.row_id ?? null}
                          onOpen={(row) => setActive(active?.row_id === row.row_id ? null : row)}
                          onEdit={(row, column) => setEvidence({ row, column })}
                          attention={attention}
                        />
                        {d.row_ids.some((id) => !byId.get(id)) && (
                          <div style={{ color: colors.muted, fontSize: font.sm }}>{P.rowMissing}</div>
                        )}
                      </td>
                    </tr>
                  )}
                </Fragment>
              );
            })}
          </tbody>
        </table>
        <div style={{ fontSize: font.sm, color: colors.muted, marginTop: space.xs }}>
          {sumGrid.copied ? P.gridCopied : P.sumGridHint}
        </div>
        </Card>
      )}

      {active && <JudgeDetailPanel row={active} onClose={() => setActive(null)} />}

      {evidence && (
        <JudgeEvidence row={evidence.row} column={evidence.column} onClose={() => setEvidence(null)} onChanged={load} />
      )}
    </div>
  );
}
