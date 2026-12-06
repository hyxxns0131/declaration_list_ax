"use client";
// 만료 임박 + 알림 메일 (DESIGN 6장): 3개월·1개월 전, 실적·해외제조업소 코드, 같은 대상·같은 단계 1번만. 담당: YHS
import { useCallback, useEffect, useState } from "react";

import { Button } from "@/components/ui/Button";
import { Modal } from "@/components/ui/Modal";
import { ErrorLine, Notice } from "@/components/ui/StateBox";
import { colors, font, space } from "@/components/ui/tokens";
import { fmtDate } from "@/lib/format";
import { getAlerts, previewAlertMail, sendAlerts } from "@/lib/api/registry";
import { useShipper } from "@/lib/hooks/useShipper";
import { REGISTRY } from "@/lib/text/registry";
import type { AlertItem, AlertsOut, MailPreview } from "@/lib/types/registry";

const A = REGISTRY.alerts;

// 카드 아이콘(12/04: 이모지 대신 선 그림). 색은 시안처럼 실적 초록·업소 파랑
function ClipboardIcon() {
  return (
    <svg width="26" height="26" viewBox="0 0 24 24" fill="none" stroke={colors.ok} strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden>
      <rect x="5" y="4" width="14" height="17" rx="2" />
      <rect x="9" y="2.5" width="6" height="3" rx="1" />
      <path d="M9 10h6M9 14h6M9 18h4" />
    </svg>
  );
}

function FactoryIcon() {
  return (
    <svg width="26" height="26" viewBox="0 0 24 24" fill="none" stroke={colors.primary} strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden>
      <path d="M3 21V10l5 3V10l5 3V10l5 3V4h3v17z" />
      <path d="M7 17h2M11 17h2M15 17h2" />
    </svg>
  );
}

// 눌러야 펼쳐지는 이름(12/04): 마우스를 올리면 밑줄
export function ToggleName({ text, open, onClick, strike }: { text: string; open: boolean; onClick: () => void; strike?: boolean }) {
  const [hover, setHover] = useState(false);
  return (
    <button
      type="button"
      onClick={onClick}
      onMouseEnter={() => setHover(true)}
      onMouseLeave={() => setHover(false)}
      aria-expanded={open}
      style={{
        all: "unset",
        cursor: "pointer",
        fontWeight: 700,
        textDecoration: [hover || open ? "underline" : "", strike ? "line-through" : ""].join(" ").trim() || "none",
      }}
    >
      {text}
    </button>
  );
}

// 펼친 자세한 정보(12/04): 화주·업소·재질·모델·대체 실적·메일
export function Detail({ a, shipper, expired }: { a: AlertItem; shipper: string; expired?: boolean }) {
  const line = (k: string, v: string) =>
    v ? (
      <div>
        <span style={{ color: colors.muted, display: "inline-block", minWidth: 72 }}>{k}</span>
        {v}
      </div>
    ) : null;
  return (
    <div style={{ marginTop: 6, padding: `${space.xs}px ${space.sm}px`, background: colors.surface, borderRadius: 8, fontSize: font.sm, color: colors.text }}>
      {line("화주", shipper)}
      {line("만료일", fmtDate(a.expires_on))}
      {a.kind === "record" ? (
        <>
          {line("제조업소", a.factory)}
          {line("재질", a.materials.join(", "))}
          {line("사용 모델", a.models.length ? a.models.join(", ") : "없음")}
          {line("대체 실적", expired ? A.expiredRecordHint : A.alt(a.alternative))}
        </>
      ) : (
        <>
          {line("업소코드", a.record_no)}
          {line("할 일", A.renew)}
        </>
      )}
      {line("메일", expired ? "보내지 않음(이미 만료)" : a.sent ? A.stageSent(a.stage) : A.notSent)}
    </div>
  );
}

export function ExpiryAlerts({ shipperId, reloadKey }: { shipperId: string; reloadKey: number }) {
  const [data, setData] = useState<AlertsOut | null>(null);
  const [preview, setPreview] = useState<MailPreview | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [msg, setMsg] = useState("");
  const [busy, setBusy] = useState(false);
  const [openKey, setOpenKey] = useState<string | null>(null);
  const { shippers } = useShipper();
  const shipperName = shippers.find((s) => s.shipper_id === shipperId)?.display_name ?? shipperId;
  const toggle = (k: string) => setOpenKey((cur) => (cur === k ? null : k));

  const load = useCallback(() => {
    getAlerts(shipperId).then(setData).catch(setError);
  }, [shipperId]);

  useEffect(() => {
    load();
  }, [load, reloadKey]);

  const send = async () => {
    setBusy(true);
    try {
      const out = await sendAlerts(shipperId);
      setMsg(out.sent ? A.sent(out.sent) : out.reason);
      setPreview(null);
      load();
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  };

  const one = data?.summary["30"] ?? 0;
  const three = data?.summary["90"] ?? 0;

  return (
    <section style={{ marginTop: space.lg }}>
      <div style={{ display: "flex", alignItems: "center", gap: space.sm }}>
        <strong>{A.title}</strong>
        <span>{A.summary(one, three)}</span>
        <span style={{ marginLeft: "auto", display: "flex", gap: space.sm }} title={data && !data.mail.ok ? `${A.mailOff} (${data.mail.reason})` : ""}>
          <Button
            small
            onClick={() => previewAlertMail(shipperId).then(setPreview).catch(setError)}
            disabled={!data?.items.length}
          >
            {A.preview}
          </Button>
          <Button small variant="primary" disabled={!data?.mail.ok || busy || !data?.items.length} onClick={send}>
            {A.send}
          </Button>
        </span>
      </div>
      {data && !data.mail.ok && <Notice tone="warn">{A.mailOff} — {data.mail.reason}</Notice>}
      {msg && <Notice>{msg}</Notice>}
      {error !== null && <ErrorLine error={error} onRetry={load} />}
      {data && data.items.length === 0 && !data.expired?.length && <p style={{ color: colors.muted }}>{A.none}</p>}
      {data && (data.items.length > 0 || !!data.expired?.length) && (
        // 12/04 시안: 정밀검사 실적 / 해외제조업소 두 카드. 카드마다 만료 가까운 순. 화면이 좁으면 위아래로
        <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(320px, 1fr))", gap: space.md, marginTop: space.md }}>
          {(["record", "factory_code"] as const).map((kind) => {
            const items = data.items.filter((a) => a.kind === kind).sort((x, y) => x.days_left - y.days_left);
            const gone = (data.expired ?? []).filter((a) => a.kind === kind);
            return (
              <div key={kind} style={{ background: colors.bg, border: `1px solid ${colors.border}`, borderRadius: 12, overflow: "hidden" }}>
                <div style={{ display: "flex", alignItems: "center", gap: space.sm, padding: `${space.sm}px ${space.md}px`, borderBottom: `1px solid ${colors.border}` }}>
                  {kind === "record" ? <ClipboardIcon /> : <FactoryIcon />}
                  <strong style={{ fontSize: font.lg }}>{A.cardTitle[kind]}</strong>
                  <span style={{ color: colors.muted }}>({items.length}{gone.length ? ` · 만료 ${gone.length}` : ""})</span>
                </div>
                {items.length === 0 && gone.length === 0 && <p style={{ color: colors.muted, padding: space.md, margin: 0 }}>{A.cardNone}</p>}
                {items.map((a, i) => {
                  const soon = a.days_left <= 30;
                  return (
                    <div
                      key={`${a.kind}:${a.record_no}`}
                      style={{ padding: `${space.sm}px ${space.md}px`, borderTop: i ? `1px solid ${colors.border}` : undefined }}
                    >
                      <div style={{ display: "flex", alignItems: "center", gap: space.sm, flexWrap: "wrap" }}>
                        <span
                          title={soon ? A.band1Full : A.band3Full}
                          style={{
                            background: soon ? colors.mismatchSoft : colors.pillWarnSoft,
                            color: soon ? colors.mismatch : colors.edited,
                            borderRadius: 8,
                            padding: "2px 10px",
                            fontWeight: 700,
                            fontSize: font.sm,
                          }}
                        >
                          {soon ? A.band1 : A.band3} · {A.days(a.days_left)}
                        </span>
                        <span style={{ marginLeft: "auto", fontSize: font.sm, color: a.sent ? colors.ok : colors.muted }}>
                          {a.sent ? `✓ ${A.stageSent(a.stage)}` : A.notSent}
                        </span>
                      </div>
                      {/* 눈에 띄는 것: 번호(업소명)·만료일만. 나머지는 이름을 눌러 펼침(12/04) */}
                      <div style={{ fontSize: font.lg, marginTop: 4 }}>
                        <ToggleName
                          text={a.kind === "factory_code" ? a.factory || a.record_no : a.record_no}
                          open={openKey === `${a.kind}:${a.record_no}`}
                          onClick={() => toggle(`${a.kind}:${a.record_no}`)}
                        />
                        <span style={{ fontSize: font.md, fontWeight: 400, marginLeft: space.sm }}>{A.expires(fmtDate(a.expires_on))}</span>
                      </div>
                      {openKey === `${a.kind}:${a.record_no}` && <Detail a={a} shipper={shipperName} />}
                    </div>
                  );
                })}
                {gone.length > 0 && (
                  // 이미 만료(12/04): 접어 둠, 메일은 안 보냄
                  <details style={{ borderTop: `1px solid ${colors.border}`, padding: `${space.sm}px ${space.md}px` }}>
                    <summary style={{ cursor: "pointer", color: colors.mismatch, fontWeight: 700 }}>{A.expiredTitle(gone.length)}</summary>
                    {gone.map((a) => (
                      <div key={`x:${a.kind}:${a.record_no}`} style={{ padding: `${space.xs}px 0`, color: colors.expired }}>
                        <ToggleName
                          strike
                          text={a.kind === "factory_code" ? a.factory || a.record_no : a.record_no}
                          open={openKey === `x:${a.kind}:${a.record_no}`}
                          onClick={() => toggle(`x:${a.kind}:${a.record_no}`)}
                        />{" "}
                        · {A.expiredOn(fmtDate(a.expires_on), -a.days_left)}
                        {openKey === `x:${a.kind}:${a.record_no}` && <Detail a={a} shipper={shipperName} expired />}
                      </div>
                    ))}
                  </details>
                )}
              </div>
            );
          })}
        </div>
      )}
      {preview && (
        <Modal
          title={A.preview}
          onClose={() => setPreview(null)}
          footer={
            <>
              <Button onClick={() => setPreview(null)}>닫기</Button>
              <Button variant="primary" disabled={!data?.mail.ok || busy || !preview.count} onClick={send}>
                {A.send}
              </Button>
            </>
          }
        >
          <p>
            <strong>제목:</strong> {preview.subject}
          </p>
          <pre style={{ whiteSpace: "pre-wrap", fontFamily: "inherit", background: colors.bgSubtle, padding: space.sm }}>
            {preview.body || A.none}
          </pre>
        </Modal>
      )}
    </section>
  );
}
