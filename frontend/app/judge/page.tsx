"use client";
// 탭 4. 재질·실적 판단 › 신고건 묶음 (DESIGN 5장). 부품 배치와 상태 연결만 한다 — 데이터는 judge·history API에서. 담당: LSY
// 품목사항(최종 확인·신고용 ZIP·검토용·같은 품목끼리)은 사이드바 '품목사항 내려받기'(/judge/item-sheet/)에 있다(12/02 위쪽 탭 5 삭제)
import { Fragment, useCallback, useEffect, useMemo, useRef, useState } from "react";

import { AppliedRules } from "@/components/judge/AppliedRules";
import { DeclarationRowsTable } from "@/components/judge/DeclarationRowsTable";
import { RowFilter, emptyFilter, needsCheck, passes } from "@/components/judge/RowFilter";
import type { RowFilterState } from "@/components/judge/RowFilter";
import { scheduleHistorySync } from "@/components/judge/historySync";
import { useSheetGrid } from "@/components/judge/useSheetGrid";
import { JUDGE_COLUMNS, JudgeEvidence } from "@/components/judge/JudgeEvidence";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { Card, PageHeader } from "@/components/ui/Card";
import { ShipperSelect } from "@/components/ui/ShipperSelect";
import { EmptyState, ErrorLine, Notice, Skeleton } from "@/components/ui/StateBox";
import { colors, font, space } from "@/components/ui/tokens";
import { shippers as getShippers } from "@/lib/api/core";
import { getColumns, getHistory } from "@/lib/api/history";
import { getDeclarations, rejudgeShipper } from "@/lib/api/judge";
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

const td = { padding: space.xs, borderBottom: `1px solid ${colors.border}`, fontSize: font.md, verticalAlign: "top" } as const;

export default function JudgePage() {
  const [shippers, setShippers] = useState<Shipper[]>([]);
  const [shipperId, setShipperId] = useState("");
  const [decls, setDecls] = useState<Declaration[] | null>(null);
  const [rows, setRows] = useState<HistoryRow[]>([]);
  const [open, setOpen] = useState<Set<string>>(new Set());
  const opened = useRef(false);
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const [evidence, setEvidence] = useState<{ row: HistoryRow; column: string } | null>(null);
  // 행이 많을 때(화주당 100~400행) 기본은 '확인할 것만'·승인 안 된 것만(12/01)
  // 12/03 회의: 판단·수정에도 검역이력의 모든 행(승인 안 된 것), 칸은 검역이력 시트 순서
  const [filter, setFilter] = useState<RowFilterState>(emptyFilter("active"));
  const [cols, setCols] = useState<string[]>([]);
  useEffect(() => {
    if (!shipperId) return;
    getColumns(shipperId)
      .then((c) => {
        const show = c.columns.filter((x) => !c.hidden.includes(x));
        const i = show.findIndex((x) => x.startsWith("재질 ("));
        if (i >= 0 && !show.includes(c.color_column)) show.splice(i + 1, 0, c.color_column);
        setCols(show);
      })
      .catch(() => setCols([]));
  }, [shipperId]);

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
      // 처음 열 때는 신고건을 모두 펼친다(12/01). 사용자가 접은 뒤 다시 불러올 때는 그대로 둔다
      if (!opened.current) setOpen(new Set(d.map((x) => x.declaration_id)));
      opened.current = true;
    } catch (e) {
      setError(e);
    }
  }, [shipperId]);

  useEffect(() => {
    setDecls(null);
    setOpen(new Set());
    opened.current = false;
    if (!shipperId) return;
    rememberShipper(shipperId);
    // 버튼 줄이기(12/01): [다시 판단]·[신고건 다시 계산]을 없애고 탭을 열 때 자동으로(확정 값·승인 행·수동 신고건은 그대로)
    setBusy(true);
    rejudgeShipper(shipperId, true)
      .catch(() => undefined) // 실패해도 저장된 결과는 보여 준다
      .then((r) => {
        if (r?.rejudged) scheduleHistorySync(shipperId); // 다시 판단으로 바뀐 값도 시트에
      })
      .finally(() => {
        setBusy(false);
        void load();
      });
  }, [shipperId, load]);

  const byId = useMemo(() => new Map(rows.map((r) => [r.row_id, r])), [rows]);
  // 신고건 요약표도 엑셀처럼(칸 고르기·이동·Ctrl+C 복사). 펼친 행 표는 따로 동작(12/01)
  const keyText = (d: Declaration) => [d.key.vessel_key, d.key.factory_code, d.key.material, d.key.color, ...d.record_nos].join(" ");
  const all = (decls ?? []).map((d, i) => ({ d, n: i + 1 }));
  // 재질이 없어 한 행씩 따로 둔 신고건 수 — 탭 2 등록 자료가 없으면 전부 여기에 걸린다(12/04)
  const noMaterial = (decls ?? []).filter((d) => d.warnings.some((w) => w.startsWith("재질이 정해지지 않아"))).length;
  const filterCols = useMemo(() => Object.keys(rows[0]?.cells ?? {}).filter((c) => c !== "비고"), [rows]);
  // 신고건은 그 안의 행 하나라도 거르기를 통과하면 보인다. '확인할 것만'은 신고건 경고(반입일 없음 등)도 포함
  const vis = all.filter(({ d }) => {
    const rs = d.row_ids.map((id) => byId.get(id)).filter((r): r is HistoryRow => !!r);
    const check = (r: HistoryRow) => needsCheck(r) || !!attention(r) || d.warnings.length > 0;
    return rs.some((r) => passes(r, filter, keyText(d), check));
  });

  const sumValues = vis.map(({ d, n }) => [
    P.group(n),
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
      boxShadow: "none", // 탭 4는 엑셀식 선택 표시 없음(12/01: 파란 테두리는 품목사항 내려받기의 최종 확인 표만)
      cursor: "cell",
    },
  });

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
            {busy && <span style={{ fontSize: font.sm, color: colors.muted }}>{P.autoJudging}</span>}
          </>
        }
      />
      {shipperId && <AppliedRules shipperId={shipperId} />}
      {error !== null && <ErrorLine error={error} onRetry={load} />}
      {!shipperId && <EmptyState text={T.pickShipper} />}
      {shipperId && decls === null && error === null && <Skeleton lines={4} />}
      {decls && decls.length === 0 && <EmptyState text={P.empty} />}
      {noMaterial > 0 && decls && <Notice tone="warn">{P.noMaterial(noMaterial, decls.length)}</Notice>}

      {decls && decls.length > 0 && (
        <Card>
        <RowFilter value={filter} onChange={setFilter} columns={filterCols} shown={vis.length} total={all.length} unit="건" />
        {vis.length === 0 && <EmptyState text={JUDGE.rowFilter.none} />}
        <div style={{ maxHeight: "70vh", overflow: "auto" }}>
        <table
          ref={sumGrid.ref}
          onKeyDown={sumGrid.onKeyDown}
          style={{ width: "100%", borderCollapse: "collapse" }}
          aria-label={P.sumGridLabel}
        >
          {/* 12/03: 신고건 요약 칸(모선·제조업소·재질·실적·행 수)은 펼친 표에 같은 값이 있어 뺌 — 신고건 줄 + 경고만 */}
          <tbody>
            {vis.map(({ d, n }, i) => {
              const isOpen = open.has(d.declaration_id);
              const flagged = d.row_ids.filter((id) => {
                const r = byId.get(id);
                return r ? attention(r) : false;
              }).length;
              return (
                <Fragment key={d.declaration_id}>
                  <tr style={{ background: colors.bgSubtle }}>
                    <td {...cell(i, 0)} style={{ ...cell(i, 0).style, whiteSpace: "nowrap" }}>
                      <Button small variant="ghost" onClick={() => toggle(d.declaration_id)}>
                        {isOpen ? "▾" : "▸"} {P.group(n)}
                      </Button>
                      {flagged > 0 && (
                        // 숫자만 있으면 뜻을 몰라서(12/03) 글자로: '확인할 행 N개'
                        <span title={P.flaggedRows(flagged)} style={{ color: colors.mismatch, fontWeight: 700, fontSize: font.sm, marginLeft: 4 }}>
                          ⚠ {P.flaggedRows(flagged)}
                        </span>
                      )}
                    </td>
                    <td colSpan={6} style={{ padding: space.xs, fontSize: font.sm }}>
                      <span style={{ marginRight: space.sm }}>
                        {P.groupWhy(d.key.vessel_key.replace(/^모선명:/, ""), d.key.factory_code, d.key.material, d.key.color ?? "")}
                      </span>
                      <span style={{ color: colors.muted, marginRight: space.sm }}>
                        {(() => {
                          const names = productNames(d.row_ids.map((id) => byId.get(id)).filter((r): r is HistoryRow => !!r));
                          return names.length ? P.groupProducts(names.slice(0, 3), names.length - 3) : null;
                        })()}
                      </span>
                      {d.warnings.map((w) => (
                        <Badge key={w} tone="mismatch" title={w}>
                          ⚠ {w.replace(/^\?\s*/, "")}
                        </Badge>
                      ))}
                    </td>
                  </tr>
                  {isOpen && (
                    <tr>
                      <td colSpan={7} style={{ padding: `${space.xs}px ${space.lg}px ${space.md}px` }}>
                        <DeclarationRowsTable
                          rows={d.row_ids.map((id) => byId.get(id)).filter((r): r is HistoryRow => !!r)}
                          activeId={null}
                          onEdit={(row, column) => setEvidence({ row, column })}
                          attention={attention}
                          decl={{ factoryCode: d.key.factory_code, material: d.key.material, recordNos: d.record_nos }}
                          columns={cols}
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
        </div>
        <div style={{ fontSize: font.sm, color: colors.muted, marginTop: space.xs }}>
          {sumGrid.copied ? P.gridCopied : P.tab4Hint}
        </div>
        </Card>
      )}


      {evidence && (
        <JudgeEvidence
          row={evidence.row}
          column={evidence.column}
          onClose={() => setEvidence(null)}
          onChanged={() => {
            void load();
            scheduleHistorySync(shipperId); // 고른 값도 몇 초 뒤 드라이브 검역이력 시트에(12/01)
          }}
        />
      )}
    </div>
  );
}


/** 신고건 안 제품 이름(겹치지 않게): 영문 제품명 → 한글 제품명 → 모델. 숫자뿐인 품목코드는 이름이 없을 때만(12/04) */
function productNames(rows: HistoryRow[]): string[] {
  const out: string[] = [];
  for (const r of rows) {
    const en = String(shown(r.cells["영문 제품명"]) ?? "").trim();
    const ko = String(shown(r.cells["한글 제품명(모델넘버)"]) ?? "").trim();
    const name = [en, ko, r.model].find((v) => v && !/^\d+$/.test(v)) ?? r.model;
    if (name && !out.includes(name)) out.push(name);
  }
  return out;
}
