"use client";
// 검역 리스트 ① 서류 가져오기: [내 PC에서 올리기] · [구글 드라이브에서 고르기] (HS 요청 11/28).
// [DB에서 고르기]는 같은 서류가 드라이브에 있어 기본으로 숨긴다(백엔드 READER_DB_IMPORT_ENABLED, HS 결정 11/30). 담당: KHS
// DB·드라이브는 폴더(= 선적 건) 목록에서 체크해 가져온다. 백엔드가 읽기만 하고, 같은 파일은 다시 가져오지 않는다.
import { useCallback, useEffect, useState } from "react";

import { pillPrimary, pillSecondary, pillDisabled } from "@/components/review/listUi";
import { Badge } from "@/components/ui/Badge";
import { Card } from "@/components/ui/Card";
import { ErrorLine, Notice } from "@/components/ui/StateBox";
import { colors, font, space } from "@/components/ui/tokens";
import { checkConnections } from "@/lib/api/core";
import { getSourcesStatus, importSource, listSource } from "@/lib/api/reader";
import { SOURCES as S } from "@/lib/text/reader";
import type { ImportOut, SourceKind, SourceListOut, SourcesStatus } from "@/lib/types/reader";

type Tab = "pc" | SourceKind;
const MAX = 20;

export function SourcePicker({
  shipperId,
  shipperName,
  onUploadPc,
  onImported,
  driveOnly = false,
}: {
  shipperId: string;
  shipperName: string;
  onUploadPc: () => void;
  onImported: () => void;
  /** 드라이브 폴더 고르기만(서류 불러오기 줄의 [드라이브에서 가져오기 ▾] › 폴더 골라서, 12/07 LSY): 제목·설명·탭 숨김 */
  driveOnly?: boolean;
}) {
  const [tab, setTab] = useState<Tab>(driveOnly ? "drive" : "pc");
  const [status, setStatus] = useState<SourcesStatus | null>(null);

  useEffect(() => {
    getSourcesStatus().then(setStatus).catch(() => setStatus(null));
  }, []);

  // [DB에서 고르기]는 백엔드 설정이 켜졌을 때만(같은 서류가 드라이브에 있어 기본 꺼짐, HS 결정 11/30)
  const tabs: { key: Tab; label: string; off?: boolean }[] = [
    { key: "pc", label: S.tabs.pc },
    ...(status?.db.enabled ? [{ key: "db" as Tab, label: S.tabs.db, off: !status.db.ok }] : []),
    { key: "drive", label: S.tabs.drive, off: status ? !status.drive.ok : false },
  ];

  return (
    <Card title={driveOnly ? undefined : S.title}>
      {!driveOnly && <p style={{ margin: `-${space.xs}px 0 ${space.md}px`, fontSize: font.sm, color: colors.muted }}>{S.sub}</p>}
      <DriveStatusLine status={status} onChecked={() => getSourcesStatus().then(setStatus).catch(() => undefined)} />
      <div role="tablist" style={{ display: driveOnly ? "none" : "flex", gap: space.xs, flexWrap: "wrap", marginBottom: space.md }}>
        {tabs.map((t) => {
          const on = t.key === tab;
          return (
            <button
              key={t.key}
              type="button"
              role="tab"
              aria-selected={on}
              onClick={() => setTab(t.key)}
              style={{
                border: `1px solid ${on ? colors.primary : colors.border}`,
                background: on ? colors.primarySoft : colors.surface,
                color: on ? colors.brand : colors.text,
                fontWeight: on ? 700 : 500,
                borderRadius: 999,
                padding: `${space.xs + 2}px ${space.md}px`,
                cursor: "pointer",
              }}
            >
              {t.label}
              {t.off && <span style={{ marginLeft: space.xs, fontSize: font.sm, color: colors.muted }}>({S.off})</span>}
            </button>
          );
        })}
      </div>

      {tab === "pc" && (
        <div style={{ display: "flex", alignItems: "center", gap: space.md, flexWrap: "wrap" }}>
          <button type="button" style={pillPrimary} onClick={onUploadPc} disabled={!shipperId}>
            ⇪ {S.pcButton}
          </button>
          <span style={{ fontSize: font.sm, color: colors.muted }}>{S.pcHint}</span>
        </div>
      )}
      {tab !== "pc" && (
        <SourceList
          key={`${tab}-${shipperId}`}
          kind={tab}
          shipperId={shipperId}
          shipperName={shipperName}
          hint={tab === "db" ? S.dbHint : S.driveHint((status?.drive.roots ?? []).join(", "))}
          onImported={onImported}
        />
      )}
    </Card>
  );
}

/** "구글 드라이브: 연결됨 / 연결 안 됨 (이유)" + [연결 검사] (연결 설정 탭과 같은 검사, 키 값은 오지 않음) */
function DriveStatusLine({ status, onChecked }: { status: SourcesStatus | null; onChecked: () => void }) {
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);

  const check = async () => {
    setBusy(true);
    try {
      const out = await checkConnections("drive");
      const row = out.rows.find((r) => r.key === "drive");
      const last = row?.last;
      setMsg({ ok: last?.state === "ok", text: last?.message ?? row?.config_reason ?? "" });
      onChecked();
    } catch (e) {
      setMsg({ ok: false, text: e instanceof Error ? e.message : String(e) });
    } finally {
      setBusy(false);
    }
  };

  const ok = msg ? msg.ok : status?.drive.ok ?? false;
  const why = msg ? msg.text : status?.drive.reason ?? "";
  return (
    <div style={{ display: "flex", alignItems: "center", gap: space.sm, flexWrap: "wrap", marginBottom: space.md, fontSize: font.sm }}>
      <span>
        <strong>{S.driveLabel}:</strong>{" "}
        {status === null && !msg ? (
          <span style={{ color: colors.muted }}>…</span>
        ) : (
          <span style={{ color: ok ? colors.ok : colors.mismatch, fontWeight: 700 }}>
            {ok ? `● ${S.driveOk}` : `○ ${S.driveOff}`}
          </span>
        )}
        {why && <span style={{ color: colors.muted }}> ({why})</span>}
      </span>
      <button type="button" style={{ ...pillSecondary, height: 28, fontSize: font.sm }} onClick={check} disabled={busy}>
        {busy ? S.driveChecking : S.driveCheck}
      </button>
    </div>
  );
}

function SourceList({
  kind,
  shipperId,
  shipperName,
  hint,
  onImported,
}: {
  kind: SourceKind;
  shipperId: string;
  shipperName: string;
  hint: string;
  onImported: () => void;
}) {
  const [all, setAll] = useState(false);
  const [data, setData] = useState<SourceListOut | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [picked, setPicked] = useState<Set<string>>(new Set());
  const [busy, setBusy] = useState(false);
  const [out, setOut] = useState<ImportOut | null>(null);

  const load = useCallback(() => {
    if (!shipperId) return;
    setData(null);
    setError(null);
    listSource(kind, shipperId, all, shipperName).then(setData).catch(setError);
  }, [kind, shipperId, all, shipperName]);

  useEffect(load, [load]);

  const toggle = (key: string) =>
    setPicked((p) => {
      const n = new Set(p);
      if (n.has(key)) n.delete(key);
      else n.add(key);
      return n;
    });

  const run = async () => {
    if (!data) return;
    const keys = [...picked];
    const labels = Object.fromEntries(data.shipments.filter((s) => picked.has(s.key)).map((s) => [s.key, s.label]));
    setBusy(true);
    setOut(null);
    setError(null);
    try {
      const res = await importSource(kind, shipperId, keys, labels);
      setOut(res);
      setPicked(new Set());
      onImported();
      load();
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  };

  const ships = data?.shipments ?? [];
  const notYet = ships.filter((s) => !s.imported).map((s) => s.key);
  const tooMany = picked.size > MAX;

  return (
    <div>
      <div style={{ display: "flex", alignItems: "center", gap: space.md, flexWrap: "wrap", marginBottom: space.sm }}>
        <span style={{ fontSize: font.sm, color: colors.muted, flex: 1, minWidth: 240 }}>{hint}</span>
        <label style={{ fontSize: font.sm, display: "flex", alignItems: "center", gap: space.xs, cursor: "pointer" }}>
          <input type="checkbox" checked={all} onChange={(e) => setAll(e.target.checked)} />
          {kind === "db" ? S.showAll : S.showAllDrive}
        </label>
        <button type="button" style={{ ...pillSecondary, height: 32, fontSize: font.sm }} onClick={load} disabled={busy}>
          ↻ {S.reload}
        </button>
      </div>

      {error !== null && <ErrorLine error={error} onRetry={load} />}
      {data === null && error === null && <p style={{ color: colors.muted, fontSize: font.sm }}>{S.loading}</p>}
      {data && data.reason && <Notice tone={data.ok ? "info" : "warn"}>{data.reason}</Notice>}

      {ships.length > 0 && (
        <>
          <div style={{ display: "flex", gap: space.sm, alignItems: "center", flexWrap: "wrap", margin: `${space.sm}px 0` }}>
            <button
              type="button"
              style={{ ...pillSecondary, height: 30, fontSize: font.sm }}
              onClick={() => setPicked(new Set(notYet.slice(0, MAX)))}
              disabled={!notYet.length || busy}
            >
              {S.pickAll}
            </button>
            {picked.size > 0 && (
              <button
                type="button"
                style={{ ...pillSecondary, height: 30, fontSize: font.sm }}
                onClick={() => setPicked(new Set())}
                disabled={busy}
              >
                {S.clear}
              </button>
            )}
            <span style={{ fontSize: font.sm, color: tooMany ? colors.mismatch : colors.muted }}>
              {tooMany ? S.max : S.picked(picked.size)}
            </span>
            <button
              type="button"
              style={{ ...pillPrimary, height: 36, marginLeft: "auto", ...(busy || !picked.size || tooMany ? pillDisabled : {}) }}
              onClick={run}
              disabled={busy || !picked.size || tooMany}
            >
              {busy ? S.running : S.run(picked.size)}
            </button>
          </div>
          <div style={{ maxHeight: 360, overflow: "auto", border: `1px solid ${colors.line}`, borderRadius: 12, background: colors.surface }}>
            <table style={{ width: "100%", borderCollapse: "collapse", fontSize: font.sm }}>
              <tbody>
                {ships.map((s) => {
                  const on = picked.has(s.key);
                  return (
                    <tr
                      key={s.key}
                      aria-selected={on}
                      onClick={() => !busy && toggle(s.key)}
                      style={{ cursor: busy ? "default" : "pointer" }}
                    >
                      <td style={{ width: 32, padding: `${space.sm}px ${space.sm + 2}px` }}>
                        <input
                          type="checkbox"
                          checked={on}
                          onChange={() => toggle(s.key)}
                          onClick={(e) => e.stopPropagation()}
                          disabled={busy}
                          aria-label={s.label}
                        />
                      </td>
                      <td style={{ padding: `${space.sm}px ${space.xs}px` }}>
                        <div style={{ fontWeight: 600, color: colors.heading }}>{s.label}</div>
                        <div style={{ color: colors.muted, marginTop: 2, whiteSpace: "nowrap", overflow: "hidden", textOverflow: "ellipsis", maxWidth: 640 }}>
                          {s.files.map((f) => f.name).join(" · ")}
                        </div>
                      </td>
                      <td style={{ padding: `${space.sm}px`, whiteSpace: "nowrap", color: colors.muted }}>
                        {s.category && <span style={{ marginRight: space.sm }}>{s.category}</span>}
                        {S.files(s.files.length)}
                      </td>
                      <td style={{ padding: `${space.sm}px ${space.md}px ${space.sm}px ${space.sm}px`, whiteSpace: "nowrap", textAlign: "right" }}>
                        {s.imported ? (
                          <Badge tone="ok">✓ {S.imported}</Badge>
                        ) : s.imported_files > 0 ? (
                          <Badge tone="edited">{S.partly(s.imported_files, s.files.length)}</Badge>
                        ) : null}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </>
      )}

      {out && <ImportSummary out={out} />}
    </div>
  );
}

function ImportSummary({ out }: { out: ImportOut }) {
  const skipped = out.results.filter((r) => r.status === "skipped").length;
  const failed = out.results.filter((r) => r.status === "failed").length;
  const done = out.results.length - skipped - failed;
  return (
    <div style={{ marginTop: space.md }}>
      <Notice tone={failed ? "warn" : "info"}>{S.done(done, skipped, failed)}</Notice>
      {(out.switched ?? 0) > 0 && <Notice tone="info">{S.switched(out.switched ?? 0)}</Notice>}
      {out.ai_note && <Notice tone="warn">{out.ai_note}</Notice>}
      <ul style={{ margin: `${space.xs}px 0 0`, paddingLeft: space.lg, fontSize: font.sm, lineHeight: 1.7 }}>
        {out.results.map((r, i) => (
          <li key={`${r.label}-${i}`}>
            <strong>{r.label}</strong> — {S.status[r.status]}
            {r.status !== "failed" && r.status !== "skipped" && ` · ${S.result(r.bl_no, r.rows)}`}
            {r.warnings.length > 0 && (
              <span style={{ color: r.status === "failed" ? colors.mismatch : colors.muted }}> · {r.warnings.join(" / ")}</span>
            )}
          </li>
        ))}
      </ul>
    </div>
  );
}
