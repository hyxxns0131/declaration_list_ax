"use client";
// 만료 알림 위 4칸(12/06 탭 간소화): 1개월 이내 / 1~3개월 × 해외제조업소 코드 / 정밀검사 실적. 아래에 이미 만료(접힘).
// 데이터는 예전 만료 알림과 같은 GET /registry/alerts. 전체 화주를 화주마다 불러 합친다(결정 ① 추천안, 백엔드 변경 없음).
// 메일 미리보기·보내기는 예전처럼 지금 고른 화주 기준. 줄을 누르면 자세히(대체 실적 등). 담당: KHS(12/04까지 YHS) · LSY
import { useCallback, useEffect, useState } from "react";

import { Detail, ToggleName } from "@/components/registry/ExpiryAlerts";
import { Button } from "@/components/ui/Button";
import { Modal } from "@/components/ui/Modal";
import { ErrorLine, Notice } from "@/components/ui/StateBox";
import { colors, font, space } from "@/components/ui/tokens";
import { fmtDate } from "@/lib/format";
import { getAlerts, previewAlertMail, sendAlerts } from "@/lib/api/registry";
import { useShipper } from "@/lib/hooks/useShipper";
import { REGISTRY } from "@/lib/text/registry";
import type { AlertItem, MailPreview } from "@/lib/types/registry";

const A = REGISTRY.alerts;
const H = REGISTRY.home;

type Item = AlertItem & { shipperId: string; shipperName: string };
type Kind = AlertItem["kind"];

const ONE_MONTH = 30; // 1개월 이내 = D-30 이하(예전 만료 알림 1개월 기준과 같음)

export function ExpiryGrid({ reloadKey }: { reloadKey: number }) {
  const { shippers, shipperId, shipperName } = useShipper();
  const [items, setItems] = useState<Item[] | null>(null);
  const [expired, setExpired] = useState<Item[]>([]);
  const [mailOk, setMailOk] = useState<{ ok: boolean; reason: string } | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [openKey, setOpenKey] = useState<string | null>(null);
  const [preview, setPreview] = useState<MailPreview | null>(null);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState("");

  const ids = shippers.map((s) => s.shipper_id).join(",");
  const load = useCallback(async () => {
    if (!shippers.length) return;
    setError(null);
    try {
      const outs = await Promise.all(shippers.map((s) => getAlerts(s.shipper_id).then((o) => ({ s, o }))));
      const tag = (s: (typeof shippers)[number], a: AlertItem): Item => ({ ...a, shipperId: s.shipper_id, shipperName: s.display_name });
      setItems(outs.flatMap(({ s, o }) => o.items.map((a) => tag(s, a))));
      setExpired(outs.flatMap(({ s, o }) => (o.expired ?? []).map((a) => tag(s, a))));
      setMailOk(outs[0]?.o.mail ?? null);
    } catch (e) {
      setError(e);
    }
    // shippers 배열은 매번 새로 만들어질 수 있어 id 목록으로만 다시 읽는다
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [ids]);

  useEffect(() => {
    void load();
  }, [load, reloadKey]);

  const send = async () => {
    if (!shipperId) return;
    setBusy(true);
    try {
      const out = await sendAlerts(shipperId);
      setMsg(out.sent ? A.sent(out.sent) : out.reason);
      setPreview(null);
      await load();
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  };

  const pick = (kind: Kind, near: boolean) =>
    (items ?? [])
      .filter((a) => a.kind === kind && (near ? a.days_left <= ONE_MONTH : a.days_left > ONE_MONTH))
      .sort((x, y) => x.days_left - y.days_left);
  const mine = (items ?? []).filter((a) => a.shipperId === shipperId);

  const box = (kind: Kind, near: boolean) => {
    const list = pick(kind, near);
    const tone = near ? colors.mismatch : colors.edited;
    return (
      <section
        key={`${kind}:${near}`}
        style={{ background: colors.bg, border: `1px solid ${colors.border}`, borderTop: `3px solid ${tone}`, borderRadius: 12, overflow: "hidden" }}
      >
        <div style={{ display: "flex", alignItems: "center", gap: space.sm, padding: `${space.sm}px ${space.md}px` }}>
          <strong style={{ fontSize: font.lg }}>{H.boxTitle[kind]}</strong>
          <span style={{ color: tone, fontWeight: 700, fontSize: font.sm }}>{list.length}건</span>
        </div>
        {list.length === 0 ? (
          <p style={{ color: colors.muted, padding: `0 ${space.md}px ${space.md}px`, margin: 0 }}>{H.none}</p>
        ) : (
          <table style={{ width: "100%", borderCollapse: "collapse", fontSize: font.sm }}>
            <thead>
              <tr style={{ background: colors.bgSubtle, color: colors.muted, textAlign: "left" }}>
                {[H.cols.no, H.cols.shipper, H.cols.expires, H.cols.days, H.cols.mail].map((c) => (
                  <th key={c} style={{ padding: `6px ${space.sm}px`, fontWeight: 600 }}>
                    {c}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {list.map((a) => {
                const k = `${a.shipperId}:${a.kind}:${a.record_no}`;
                return (
                  <tr key={k} style={{ borderTop: `1px solid ${colors.border}`, verticalAlign: "top" }}>
                    <td style={{ padding: `6px ${space.sm}px` }}>
                      <ToggleName
                        text={a.kind === "factory_code" ? [a.record_no, a.factory].filter(Boolean).join(" · ") : a.record_no}
                        open={openKey === k}
                        onClick={() => setOpenKey(openKey === k ? null : k)}
                      />
                      {openKey === k && <Detail a={a} shipper={a.shipperName} />}
                    </td>
                    <td style={{ padding: `6px ${space.sm}px`, whiteSpace: "nowrap" }}>{a.shipperName}</td>
                    <td style={{ padding: `6px ${space.sm}px`, whiteSpace: "nowrap" }}>{fmtDate(a.expires_on)}</td>
                    <td style={{ padding: `6px ${space.sm}px`, color: tone, fontWeight: 700 }}>{A.days(a.days_left)}</td>
                    <td style={{ padding: `6px ${space.sm}px`, color: a.sent ? colors.ok : colors.muted, whiteSpace: "nowrap" }}>
                      {a.sent ? `✓ ${A.stageSent(a.stage)}` : A.notSent}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        )}
      </section>
    );
  };

  const goneF = expired.filter((a) => a.kind === "factory_code");
  const goneR = expired.filter((a) => a.kind === "record");
  const grid = { display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(380px, 1fr))", gap: space.md } as const;
  const label = { fontSize: font.sm, color: colors.muted, margin: `${space.md}px 0 ${space.xs}px` } as const;

  return (
    <div>
      <div style={{ display: "flex", justifyContent: "flex-end", gap: space.sm, alignItems: "center" }} title={mailOk && !mailOk.ok ? `${A.mailOff} (${mailOk.reason})` : ""}>
        {shipperId && <span style={{ fontSize: font.sm, color: colors.muted }}>{H.mailFor(shipperName)}</span>}
        <Button small disabled={!shipperId || !mine.length} onClick={() => previewAlertMail(shipperId).then(setPreview).catch(setError)}>
          {A.preview}
        </Button>
        <Button small variant="primary" disabled={!shipperId || !mailOk?.ok || busy || !mine.length} onClick={send}>
          {A.send}
        </Button>
      </div>
      {mailOk && !mailOk.ok && <Notice tone="warn">{A.mailOff} — {mailOk.reason}</Notice>}
      {msg && <Notice>{msg}</Notice>}
      {error !== null && <ErrorLine error={error} onRetry={() => void load()} />}

      <div style={label}>{H.band1}</div>
      <div style={grid}>{(["factory_code", "record"] as const).map((k) => box(k, true))}</div>
      <div style={label}>{H.band3}</div>
      <div style={grid}>{(["factory_code", "record"] as const).map((k) => box(k, false))}</div>

      {expired.length > 0 && (
        <details style={{ marginTop: space.sm }}>
          <summary style={{ cursor: "pointer", color: colors.mismatch, fontSize: font.sm }}>{H.expired(goneF.length, goneR.length)}</summary>
          {expired.map((a) => {
            const k = `x:${a.shipperId}:${a.kind}:${a.record_no}`;
            return (
              <div key={k} style={{ padding: `${space.xs}px 0`, color: colors.expired, fontSize: font.sm }}>
                <ToggleName
                  strike
                  text={`${A.kind[a.kind]} ${a.kind === "factory_code" ? a.factory || a.record_no : a.record_no}`}
                  open={openKey === k}
                  onClick={() => setOpenKey(openKey === k ? null : k)}
                />{" "}
                · {a.shipperName} · {A.expiredOn(fmtDate(a.expires_on), -a.days_left)}
                {openKey === k && <Detail a={a} shipper={a.shipperName} expired />}
              </div>
            );
          })}
        </details>
      )}

      {preview && (
        <Modal
          title={A.preview}
          onClose={() => setPreview(null)}
          footer={
            <>
              <Button onClick={() => setPreview(null)}>닫기</Button>
              <Button variant="primary" disabled={!mailOk?.ok || busy || !preview.count} onClick={send}>
                {A.send}
              </Button>
            </>
          }
        >
          <p>
            <strong>제목:</strong> {preview.subject}
          </p>
          <pre style={{ whiteSpace: "pre-wrap", fontFamily: "inherit", background: colors.bgSubtle, padding: space.sm }}>{preview.body || A.none}</pre>
        </Modal>
      )}
    </div>
  );
}
