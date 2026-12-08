"use client";
// 정밀검사 실적을 엑셀처럼(HS 요청 12/07): 만료 알림 첫 화면 '정밀검사 실적 자세히'와 사이드바 › 실적 관리가 같이 쓴다. 담당: KHS
// - 머리글 포함 복사(엑셀에 그대로 붙여 넣기) · 엑셀 내려받기 · 구글 드라이브 '실적관리_{화주}사' 시트 자동 반영(열 때·고친 뒤 3초)
import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import { RecordGrid, toTsv } from "@/components/registry/RecordGrid";
import { LawWatchButton } from "@/components/registry/LawWatchButton";
import { SpecLawButton } from "@/components/registry/SpecLawButton";
import { Button } from "@/components/ui/Button";
import { EmptyState, ErrorLine, Notice, Skeleton } from "@/components/ui/StateBox";
import { colors, font, space } from "@/components/ui/tokens";
import {
  downloadRecordXlsx,
  fillRecordBlanks,
  getRecordTable,
  saveRecordCells,
  syncRecordSheet,
  type RecordCell,
  type RecordLine,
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
  // 필터 3개(12/07 HS 요청, 회사 실적관리 시트의 필터 단추처럼): 제조사 · 재질 · 모델, 모두 걸면 AND
  const [pick, setPick] = useState<Picks>({ factory: "", material: "", model: "" });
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
    // 열 때 빈 칸 채우기(신청일 = 유니패스, 검체 재질·색상 = 검역이력, HS 12/07) → 채웠으면 다시 읽기 → 시트 반영(값이 그대로면 쓰지 않음)
    let alive = true;
    fillRecordBlanks(shipperId)
      .then((out) => {
        const n = Object.keys(out.filled).length;
        if (alive && n > 0) {
          setMsg(S.filled(n));
          load();
        }
      })
      .catch(() => undefined)
      .finally(() => alive && sync());
    return () => {
      alive = false;
      if (timer.current) window.clearTimeout(timer.current);
    };
  }, [load, sync, reloadKey, shipperId]);

  // 찾기: 맞는 실적 줄만 남기고, 그 줄이 속한 업소·재질 띠·머리글은 같이 둔다
  const lines = useMemo(() => (table ? filterLines(table.lines, q, pick) : []), [table, q, pick]);
  const opts = useMemo(() => (table ? filterOptions(table.lines) : { factory: [], material: [], model: [] }), [table]);
  useEffect(() => setPick({ factory: "", material: "", model: "" }), [shipperId]);
  const rowCount = (ls: RecordLine[]) => ls.filter((x) => x.kind === "row").length;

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
      await navigator.clipboard.writeText(toTsv(plainRows(lines, table.columns.length)));
      setMsg(S.copied(rowCount(lines)));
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


  return (
    <div>
      {/* 숫자는 한 줄로 작게(12/07 HS 요청: 카드 4개가 자리를 많이 차지함) */}
      <div style={{ display: "flex", gap: space.md, alignItems: "baseline", flexWrap: "wrap", fontSize: font.sm, color: colors.muted }}>
        {[
          { label: REGISTRY.stats.all, value: table?.counts.all, color: colors.primary },
          { label: REGISTRY.stats.valid, value: table?.counts["유효"], color: colors.ok },
          { label: REGISTRY.stats.soon, value: table?.counts["만료 임박"], color: colors.edited },
          { label: REGISTRY.stats.expired, value: table?.counts["만료"], color: colors.expired },
        ].map((x) => (
          <span key={x.label}>
            {x.label} <b style={{ fontSize: font.md, color: x.color }}>{x.value ?? "…"}</b>
          </span>
        ))}
      </div>
      <div style={{ display: "flex", gap: space.sm, alignItems: "center", flexWrap: "wrap", margin: `${space.sm}px 0` }}>
        {(["factory", "material", "model"] as const).map((k) => (
          <FilterPill
            key={k}
            label={S.filters[k]}
            value={pick[k]}
            options={opts[k]}
            onChange={(v) => setPick((p) => ({ ...p, [k]: v }))}
          />
        ))}
        <input
          value={q}
          onChange={(e) => setQ(e.target.value)}
          placeholder={S.search}
          aria-label={S.search}
          style={{ padding: `${space.xs}px ${space.sm}px`, border: `1px solid ${colors.border}`, borderRadius: 6, minWidth: 180 }}
        />
        {(pick.factory || pick.material || pick.model || q) && (
          <Button
            small
            variant="ghost"
            onClick={() => {
              setPick({ factory: "", material: "", model: "" });
              setQ("");
            }}
          >
            {S.filters.clear}
          </Button>
        )}
        {table && <span style={{ fontSize: font.sm, color: colors.muted }}>{S.shown(rowCount(lines), table.counts.all)}</span>}
        <span style={{ marginLeft: "auto", display: "flex", gap: space.xs }}>
          <SpecLawButton />
          <LawWatchButton />
          <Button small disabled={!table?.counts.all} onClick={copyAll}>
            {S.copy}
          </Button>
          <Button small variant="primary" disabled={!table?.counts.all} onClick={download}>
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
      {table && table.counts.all === 0 && <EmptyState text={REGISTRY.empty} />}
      {table && table.counts.all > 0 && (
        <RecordGrid table={table} lines={lines} onSave={onSave} onReadonly={(c) => setMsg(S.readonly(c.join(", ")))} />
      )}
    </div>
  );
}

type Picks = { factory: string; material: string; model: string };

const split = (t: string) =>
  t
    .split(",")
    .map((x) => x.trim())
    .filter(Boolean);
const materialsOf = (band: string) => split(band.replace(/^■\s*/, ""));
const modelsOf = (values: string[]) => split(values[0] ?? "").filter((m) => m !== "(제품명 없음)");

/** 필터 목록: 업소(업소명 (코드)) · 재질(띠의 재질 하나하나) · 모델(제품명 칸), 가나다 순 */
function filterOptions(all: RecordLine[]): { factory: string[]; material: string[]; model: string[] } {
  const f = new Set<string>();
  const m = new Set<string>();
  const md = new Set<string>();
  for (const x of all) {
    if (x.kind === "factory") f.add(x.text);
    else if (x.kind === "material") materialsOf(x.text).forEach((v) => m.add(v));
    else if (x.kind === "row") modelsOf(x.values).forEach((v) => md.add(v));
  }
  const sort = (st: Set<string>) => [...st].sort((a, b) => a.localeCompare(b, "ko"));
  return { factory: sort(f), material: sort(m), model: sort(md) };
}

/** 필터(제조사·재질·모델, AND) + 찾기 글자: 맞는 실적 줄 + 그 줄의 업소·재질 띠·머리글(빈 줄은 묶음 사이에만) */
function filterLines(all: RecordLine[], q: string, pick: Picks): RecordLine[] {
  const t = q.trim().toLowerCase();
  if (!t && !pick.factory && !pick.material && !pick.model) return all;
  const out: RecordLine[] = [];
  let factory = "";
  let factoryLine: RecordLine | null = null;
  let material = "";
  let band: RecordLine[] = [];
  let factoryOut = false;
  for (const x of all) {
    if (x.kind === "factory") {
      factory = x.text;
      factoryLine = x;
      factoryOut = false;
      band = [];
    } else if (x.kind === "material") {
      material = x.text;
      band = [x];
    } else if (x.kind === "header") band.push(x);
    else if (x.kind === "row") {
      if (pick.factory && factory !== pick.factory) continue;
      if (pick.material && !materialsOf(material).includes(pick.material)) continue;
      if (pick.model && !modelsOf(x.values).includes(pick.model)) continue;
      if (t && !`${factory} ${material} ${x.values.join(" ")}`.toLowerCase().includes(t)) continue;
      if (!factoryOut && factoryLine) {
        if (out.length) out.push({ kind: "blank" });
        out.push(factoryLine);
        factoryOut = true;
      } else if (band.length && out[out.length - 1]?.kind === "row") out.push({ kind: "blank" });
      out.push(...band);
      band = [];
      out.push(x);
    }
  }
  return out;
}

/** 필터 단추(회사 시트처럼 진한 알약 모양): 이름 왼쪽, 고른 값(없으면 '전체') 오른쪽 */
function FilterPill({
  label,
  value,
  options,
  onChange,
}: {
  label: string;
  value: string;
  options: string[];
  onChange: (v: string) => void;
}) {
  return (
    <label
      style={{
        display: "inline-flex",
        alignItems: "center",
        gap: space.sm,
        background: value ? colors.primary : "#3c4043",
        color: "#fff",
        borderRadius: 18,
        padding: `4px ${space.sm}px 4px ${space.md}px`,
        fontSize: font.sm,
        fontWeight: 700,
      }}
    >
      <span aria-hidden>☰</span>
      <span>{label}</span>
      <select
        value={value}
        onChange={(e) => onChange(e.target.value)}
        aria-label={label}
        style={{ background: "transparent", color: "#fff", border: "none", fontWeight: 700, fontSize: font.sm, maxWidth: 220, cursor: "pointer" }}
      >
        <option value="" style={{ color: colors.text }}>
          {REGISTRY.recordSheet.filters.all}
        </option>
        {options.map((o) => (
          <option key={o} value={o} style={{ color: colors.text }}>
            {o}
          </option>
        ))}
      </select>
    </label>
  );
}

/** 머리글 포함 복사: 화면 줄 그대로(업소·재질 띠·머리글·실적·빈 줄) → 엑셀에 붙이면 같은 모양 */
function plainRows(ls: RecordLine[], n: number): string[][] {
  return ls.map((x) => {
    if (x.kind === "blank") return [];
    if (x.kind === "factory") return [x.text];
    if (x.kind === "material") return [x.text, ...Array<string>(Math.max(n - 2, 0)).fill(""), x.spec];
    return x.values;
  });
}
