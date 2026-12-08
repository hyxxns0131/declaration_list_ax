"use client";
// 공전 개정 알림 — 실적 관리 '재질 구분 기준' 옆 작은 버튼 → 팝업 + 메인 화면 알림 표(HS 요청 12/08). 담당: KHS
// 법제처 OPEN API(행정규칙)로 '기구 및 용기·포장의 기준 및 규격' 발령 목록을 받아, 확인 안 한 개정을 체크하게 한다.
// 기존 도구 실적 시트의 '🔔 알림 · 확인 안 한 n건' 표와 같은 쓰임. 링크는 국가법령정보센터 고시 본문.
import { useCallback, useEffect, useState } from "react";
import { createPortal } from "react-dom";

import { Button } from "@/components/ui/Button";
import { Modal } from "@/components/ui/Modal";
import { ErrorLine } from "@/components/ui/StateBox";
import { colors, font, space } from "@/components/ui/tokens";
import { confirmLawRevision, getLawSummary, getLawWatch, type LawRevision, type LawSummary, type LawWatchOut } from "@/lib/api/registry";
import { REGISTRY } from "@/lib/text/registry";

const L = REGISTRY.lawWatch;
const cell = { border: "1px solid #444", padding: "6px 10px", fontSize: font.sm, verticalAlign: "middle" } as const;
const head = { ...cell, background: "#cccccc", fontWeight: 700 } as const;

/** [?]에 마우스를 올리면 그 개정이 우리 재질과 관련 있는지 먼저 요약(HS 요청 12/08). 처음 올릴 때 한 번 불러온다 */
function SummaryHint({ seq }: { seq: string }) {
  const [open, setOpen] = useState(false);
  const [data, setData] = useState<LawSummary | null>(null);
  const [err, setErr] = useState("");
  const show = () => {
    setOpen(true);
    if (data || err) return;
    getLawSummary(seq)
      .then(setData)
      .catch((e: unknown) => setErr(e instanceof Error ? e.message : String(e)));
  };
  return (
    <span
      style={{ position: "relative", display: "inline-block", marginLeft: 6 }}
      onMouseEnter={show}
      onMouseLeave={() => setOpen(false)}
      onFocus={show}
      onBlur={() => setOpen(false)}
    >
      <span
        tabIndex={0}
        role="button"
        aria-label={L.summaryLabel}
        style={{
          display: "inline-block",
          minWidth: 18,
          padding: "0 4px",
          border: `1px solid ${colors.muted}`,
          borderRadius: 4,
          fontSize: font.sm,
          fontWeight: 700,
          color: colors.muted,
          cursor: "help",
          textAlign: "center",
          lineHeight: "16px",
        }}
      >
        ?
      </span>
      {open && (
        <div
          role="tooltip"
          style={{
            position: "absolute",
            top: "calc(100% + 6px)",
            left: 0,
            zIndex: 50,
            width: 520,
            maxWidth: "70vw",
            background: "#fff",
            border: `1px solid ${colors.border}`,
            borderRadius: 8,
            boxShadow: "0 8px 24px rgba(30,42,68,0.18)",
            padding: "10px 12px",
            fontSize: font.sm,
            fontWeight: 400,
            color: colors.text,
            whiteSpace: "normal",
            textAlign: "left",
            lineHeight: 1.6,
          }}
        >
          {err ? (
            <span style={{ color: colors.mismatch }}>{err}</span>
          ) : !data ? (
            <span style={{ color: colors.muted }}>{L.summaryLoading}</span>
          ) : (
            <>
              <div style={{ fontWeight: 700, color: data.related ? colors.mismatch : colors.text }}>{data.head}</div>
              <div>
                {data.target}
                {data.ours && <span style={{ fontWeight: 700 }}>{`  ← 우리 재질: ${data.ours}`}</span>}
              </div>
              {data.items.map((it) => (
                <div key={it.category} style={{ marginTop: 4 }}>
                  {data.items.length > 1 && <div style={{ fontWeight: 700 }}>[{it.category}]</div>}
                  {it.lines.length ? it.lines.map((l) => <div key={l}>· {l}</div>) : <div style={{ color: colors.muted }}>{L.summaryNoItems}</div>}
                </div>
              ))}
              {data.main && (
                <div style={{ marginTop: 6 }}>
                  <b>{L.summaryMain}</b> {data.main}
                </div>
              )}
              <div style={{ marginTop: 6, color: colors.muted }}>{L.summaryNote(data.source)}</div>
            </>
          )}
        </div>
      )}
    </span>
  );
}

function LawLink({ r }: { r: LawRevision }) {
  return (
    <a href={r.url} target="_blank" rel="noopener noreferrer" style={{ color: colors.primary }}>
      {L.line(r)}
    </a>
  );
}

/** 법제처 공전 개정 목록 불러오기·확인 체크 (버튼 팝업·메인 화면 알림이 같이 씀) */
function useLawWatch() {
  const [data, setData] = useState<LawWatchOut | null>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");

  const load = useCallback(async (refresh = false) => {
    setBusy(true);
    setErr("");
    try {
      setData(await getLawWatch(refresh));
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const toggle = async (seq: string, on: boolean) => {
    setErr("");
    try {
      setData(await confirmLawRevision(seq, on));
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e));
    }
  };
  return { data, busy, err, load, toggle };
}

/** 🔔 알림 · 확인 안 한 n건 표(기존 도구 시트 알림 표 모양) */
function AlertTable({ items, onToggle }: { items: LawRevision[]; onToggle: (seq: string, on: boolean) => void }) {
  const n = items.filter((r) => !r.confirmed_at).length;
  return (
    <table style={{ borderCollapse: "collapse", width: "100%", background: "#fff" }}>
      <thead>
        <tr>
          <th style={{ ...head, textAlign: "left" }} colSpan={2}>
            {n || !items.length ? L.alertHead(n) : L.currentHead}
          </th>
          <th style={{ ...head, textAlign: "center", width: 90 }}>{L.confirm}</th>
        </tr>
      </thead>
      <tbody>
        {items.length === 0 ? (
          <tr>
            <td style={{ ...cell, color: colors.muted }} colSpan={3}>
              {L.none}
            </td>
          </tr>
        ) : (
          items.map((r) => (
            <tr key={r.seq}>
              <td style={{ ...cell, fontWeight: 700, whiteSpace: "nowrap" }}>
                {r.confirmed_at ? L.current : L.found(r.found_at)}
              </td>
              <td style={cell}>
                <LawLink r={r} /> · {r.kind} · 시행 {r.effective}
                <SummaryHint seq={r.seq} />
              </td>
              <td style={{ ...cell, textAlign: "center" }}>
                <input type="checkbox" aria-label={`${r.no} ${L.confirm}`} checked={!!r.confirmed_at} onChange={(e) => onToggle(r.seq, e.target.checked)} />
              </td>
            </tr>
          ))
        )}
      </tbody>
    </table>
  );
}

/** 팝업 위 표: 확인 안 한 개정 + 현행(가장 최근) 개정은 확인했어도 늘 보인다(HS 요청 12/08) */
function topItems(data: LawWatchOut | null): LawRevision[] {
  if (!data) return [];
  const cur = data.recent[0];
  return cur && !data.unconfirmed.some((r) => r.seq === cur.seq) ? [cur, ...data.unconfirmed] : data.unconfirmed;
}

/** 메인 화면(만료 알림) 위 알림: 확인 안 한 공전 개정이 있을 때만 보인다(HS 요청 12/08) */
export function LawAlertBanner() {
  const { data, err, toggle } = useLawWatch();
  if (err) return null; // 메인 화면은 조용히(실적 관리 버튼 팝업에서 이유를 본다)
  if (!data?.unconfirmed.length) return null;
  return (
    <div style={{ marginBottom: space.md }}>
      <AlertTable items={data.unconfirmed} onToggle={(seq, on) => void toggle(seq, on)} />
    </div>
  );
}

export function LawWatchButton() {
  const [open, setOpen] = useState(false);
  const { data, busy, err, load, toggle } = useLawWatch();

  const n = data?.unconfirmed.length ?? 0;
  return (
    <>
      <Button small variant="ghost" onClick={() => setOpen(true)} aria-haspopup="dialog" title={L.hint}>
        📜 {L.button}
        {n > 0 && (
          <span
            aria-label={`확인 안 한 ${n}건`}
            style={{ marginLeft: 4, background: colors.mismatch, color: "#fff", borderRadius: 9, padding: "0 6px", fontWeight: 700 }}
          >
            {n}
          </span>
        )}
      </Button>
      {open &&
        createPortal(
          <Modal title={L.title} onClose={() => setOpen(false)} width={860}>
            {err && <ErrorLine error={err} />}
            {data?.error && <ErrorLine error={data.error} />}
            <div style={{ marginBottom: space.lg }}>
              <AlertTable items={topItems(data)} onToggle={(seq, on) => void toggle(seq, on)} />
            </div>

            <h3 style={{ margin: `0 0 ${space.xs}px`, fontSize: font.md }}>{L.recent}</h3>
            <table style={{ borderCollapse: "collapse", width: "100%", marginBottom: space.md }}>
              <thead>
                <tr>
                  <th style={head}>{L.cols.no}</th>
                  <th style={head}>{L.cols.kind}</th>
                  <th style={head}>{L.cols.issued}</th>
                  <th style={head}>{L.cols.effective}</th>
                  <th style={head}>{L.cols.confirmed}</th>
                </tr>
              </thead>
              <tbody>
                {data?.recent.map((r) => (
                  <tr key={r.seq}>
                    <td style={cell}>
                      <LawLink r={r} />
                    </td>
                    <td style={cell}>{r.kind}</td>
                    <td style={cell}>{r.issued}</td>
                    <td style={cell}>{r.effective}</td>
                    <td style={{ ...cell, color: r.confirmed_at ? colors.muted : colors.mismatch }}>
                      {r.baseline ? L.baseline : r.confirmed_at ? L.confirmedOn(r.confirmed_at) : "확인 안 함"}
                      {r.confirmed_at && !r.baseline && (
                        <input
                          type="checkbox"
                          style={{ marginLeft: 6 }}
                          aria-label={`${r.no} 확인 취소`}
                          checked
                          onChange={(e) => void toggle(r.seq, e.target.checked)}
                        />
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>

            <div style={{ display: "flex", alignItems: "center", gap: space.sm }}>
              <span style={{ fontSize: font.sm, color: colors.muted }}>{L.checked(data?.checked_at ?? "")}</span>
              <Button small disabled={busy} onClick={() => void load(true)}>
                {busy ? "확인하는 중…" : L.refresh}
              </Button>
            </div>
            <p style={{ margin: `${space.sm}px 0 0`, fontSize: font.sm, color: colors.muted }}>{L.note}</p>
          </Modal>,
          document.body,
        )}
    </>
  );
}
