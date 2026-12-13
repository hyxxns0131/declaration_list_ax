"use client";
// 만료 알림: 기간 카드·요약 차트·기간별 목록·오른쪽 상세. 이미 만료된 항목은 아래 접힘 목록 유지.
// 데이터는 예전 만료 알림과 같은 GET /registry/alerts. 전체 화주를 화주마다 불러 합친다(결정 ① 추천안, 백엔드 변경 없음).
// 번호를 누르면 오른쪽에서 자세히(대체 실적 등). 메일 알림 보내기는 없앰(HS 결정 12/06). 담당: KHS(12/04까지 YHS) · LSY
import { useCallback, useEffect, useRef, useState } from "react";

import { Detail, ToggleName } from "@/components/registry/ExpiryAlerts";
import { ErrorLine } from "@/components/ui/StateBox";
import { colors, font, space } from "@/components/ui/tokens";
import { fmtDate } from "@/lib/format";
import { getAlerts } from "@/lib/api/registry";
import { useShipper } from "@/lib/hooks/useShipper";
import { REGISTRY } from "@/lib/text/registry";
import type { AlertItem } from "@/lib/types/registry";

const A = REGISTRY.alerts;
const H = REGISTRY.home;

type Item = AlertItem & { shipperId: string; shipperName: string };

// 12/11 SAMC 회의: 1개월 이내(0~30)·1~3개월(31~90)·1년(91~365) 3칸. 만료까지 남은 날(days_left) 기준, 칸끼리 겹치지 않음
const PERIOD_DAYS = { near: 30, later: 90, year: 365 } as const;
type Period = keyof typeof PERIOD_DAYS;
const PERIODS: readonly Period[] = ["near", "later", "year"];
const ONE_MONTH = PERIOD_DAYS.near; // 남은 날 빨간 강조(urgent)는 1개월 이내만
/** 남은 날 → 기간 칸(1년 넘으면 null). 아래 끝은 앞 칸의 위 끝 + 1 */
const periodOf = (daysLeft: number): Period | null =>
  daysLeft < 0 ? null : PERIODS.find((p) => daysLeft <= PERIOD_DAYS[p]) ?? null;

function ExpiryIcon({ kind }: { kind: "calendar" | "clock" | "factory_code" | "record" }) {
  return <svg width="1em" height="1em" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" aria-hidden>
    {kind === "calendar" ? <><rect x="3" y="5" width="18" height="16" rx="2" /><path d="M7 2v6M17 2v6M3 11h18M7 15h1M12 15h1M17 15h1M7 18h1M12 18h1" /></> :
      kind === "clock" ? <><circle cx="12" cy="13" r="8" /><path d="M12 8v5h4M4 3 1 6M20 3l3 3M6 20l-2 3M18 20l2 3" /></> :
      kind === "factory_code" ? <><path d="m12 2 9 5v10l-9 5-9-5V7zM3 7l9 5 9-5M12 12v10M7.5 4.5l9 5" /></> :
      <><path d="M9 2h6M10 2v7L3 20q-1 2 2 2h14q3 0 2-2L14 9V2M7 15h10" /><circle cx="11" cy="18" r="1" /></>}
  </svg>;
}

export function ExpiryGrid({ reloadKey }: { reloadKey: number }) {
  const { shippers } = useShipper();
  const [items, setItems] = useState<Item[] | null>(null);
  const [expired, setExpired] = useState<Item[]>([]);
  const [error, setError] = useState<unknown>(null);
  const [openKey, setOpenKey] = useState<string | null>(null);

  const [selected, setSelected] = useState<Item | null>(null);
  const closeButton = useRef<HTMLButtonElement>(null);
  const returnFocus = useRef<HTMLButtonElement | null>(null);
  const [entrance, setEntrance] = useState(0);
  const animated = useRef(false);
  const closeDetail = useCallback(() => { setSelected(null); returnFocus.current?.focus(); }, []);
  useEffect(() => {
    if (!selected) return;
    closeButton.current?.focus();
    const onKey = (event: KeyboardEvent) => { if (event.key === "Escape") closeDetail(); };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [selected, closeDetail]);
  useEffect(() => {
    if (items === null || animated.current) return;
    animated.current = true;
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) { setEntrance(1); return; }
    let frame = 0;
    const start = performance.now();
    const tick = (now: number) => {
      const progress = Math.min(1, (now - start) / 600);
      setEntrance(1 - (1 - progress) ** 3);
      if (progress < 1) frame = requestAnimationFrame(tick);
    };
    frame = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(frame);
  }, [items]);

  const ids = shippers.map((s) => s.shipper_id).join(",");
  const load = useCallback(async () => {
    if (!shippers.length) return;
    setError(null);
    try {
      const outs = await Promise.all(shippers.map((s) => getAlerts(s.shipper_id, PERIOD_DAYS.year).then((o) => ({ s, o }))));
      const tag = (s: (typeof shippers)[number], a: AlertItem): Item => ({ ...a, shipperId: s.shipper_id, shipperName: s.display_name });
      setItems(outs.flatMap(({ s, o }) => o.items.map((a) => tag(s, a))));
      setExpired(outs.flatMap(({ s, o }) => (o.expired ?? []).map((a) => tag(s, a))));
    } catch (e) {
      setError(e);
    }
    // shippers 배열은 매번 새로 만들어질 수 있어 id 목록으로만 다시 읽는다
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [ids]);

  useEffect(() => {
    void load();
  }, [load, reloadKey]);

  const sorted = [...(items ?? [])].sort((a, b) => a.days_left - b.days_left);
  const byPeriod = (p: Period) => sorted.filter((a) => periodOf(a.days_left) === p);
  const total = sorted.filter((a) => periodOf(a.days_left) !== null).length;
  const count = (n: number) => items === null ? "–" : Math.round(n * entrance);
  const [period, setPeriod] = useState<Period>("near");
  // 왼쪽 판 3칸 = 기간(해외제조업소 코드 + 정밀검사 실적 합계, 12/11 SAMC 회의). 누르면 오른쪽 목록이 그 기간으로(종류 거르기 없음)
  const list = byPeriod(period);
  const cells = PERIODS.map((p) => ({ p, value: byPeriod(p).length }));
  const rows = (entries: Item[]) => entries.map((a) => {
    const k = `${a.shipperId}:${a.kind}:${a.record_no}`;
    return (
      <tr key={k} aria-selected={selected?.shipperId === a.shipperId && selected?.record_no === a.record_no && selected?.kind === a.kind}>
        <td><span className="expiry-kind-icon" aria-hidden><ExpiryIcon kind={a.kind} /></span>{H.boxTitle[a.kind]}</td>
        <td><button type="button" className="expiry-detail-trigger" aria-expanded={selected?.shipperId === a.shipperId && selected?.record_no === a.record_no && selected?.kind === a.kind} aria-controls="expiry-detail-panel" onClick={(event) => { returnFocus.current = event.currentTarget; setSelected(a); }}>{a.record_no}</button></td>
        <td>{a.shipperName}</td>
        <td>{fmtDate(a.expires_on)}</td>
        <td><span className={`expiry-days ${a.days_left <= ONE_MONTH ? "urgent" : ""}`}>{A.days(a.days_left)}</span></td>
      </tr>
    );
  });

  const goneF = expired.filter((a) => a.kind === "factory_code");
  const goneR = expired.filter((a) => a.kind === "record");
  return (
    <div className="expiry-dashboard">
      {error !== null && <ErrorLine error={error} onRetry={() => void load()} />}
      <div className="samc-summary">
        <section className="samc-total" aria-label="전체 만료 알림">
          <div className="samc-total-value">
            <h2>전체 만료 알림</h2>
            <strong>{count(total)}<small>건</small></strong>
            <p>조회된 만료 대상</p>
          </div>
          {/* 3칸 배치: globals.css(PM 소유)의 samc-periods-4는 4칸용이라 열 수만 여기서 3으로 덮는다(CSS 변경은 PM 요청) */}
          <div className="samc-periods samc-periods-4" role="group" aria-label={H.periodsLabel} style={{ gridTemplateColumns: `repeat(${PERIODS.length}, minmax(0, 1fr))`, gridTemplateRows: "auto" }}>
            {cells.map((c) => (
              <button type="button" key={c.p} className={c.p} aria-pressed={period === c.p} onClick={() => setPeriod(c.p)}>
                <span>{H.periods[c.p]}</span>
                <strong>{count(c.value)}<small>건</small></strong>
              </button>
            ))}
          </div>
        </section>
        {/* 오른쪽 반: 만료 예정 목록(HS 12/10: 중복 카드 4칸 대신 목록을 위로, 반반) */}
        <div className={`expiry-workspace ${selected ? "has-detail" : ""}`}>
        <section key={period} className={`expiry-list ${period === "near" ? "urgent" : ""}`}>
          <div className="expiry-list-heading">
            <h2>만료 예정 목록</h2>
            <div className="samc-list-filters" role="group" aria-label={H.periodsLabel}>
              {PERIODS.map((p) => (
                <button type="button" key={p} aria-pressed={period === p} onClick={() => setPeriod(p)}>{H.periods[p]}</button>
              ))}
            </div>
          </div>
          <div className="expiry-table-wrap" aria-live="polite" aria-atomic="false">
            <table><thead><tr><th>구분</th><th>코드 / 실적</th><th>{H.cols.shipper}</th><th>{H.cols.expires}</th><th>{H.cols.days}</th></tr></thead><tbody>{rows(list)}</tbody></table>
            {items === null && <p className="expiry-empty">{error === null ? "알림을 불러오는 중…" : "알림을 불러오지 못했습니다"}</p>}
            {items !== null && list.length === 0 && <p className="expiry-empty">{H.none}</p>}
          </div>
        </section>
        {selected && <aside id="expiry-detail-panel" className="expiry-detail-panel" aria-labelledby="expiry-detail-title">
          <div className="expiry-detail-header"><h2 id="expiry-detail-title">만료 상세</h2><button ref={closeButton} type="button" onClick={closeDetail} aria-label="상세 닫기">×</button></div>
          <div className="expiry-detail-identity"><ExpiryIcon kind={selected.kind} /><strong>{selected.record_no}</strong><span className={`expiry-days ${selected.days_left <= ONE_MONTH ? "urgent" : ""}`}>{A.days(selected.days_left)}</span></div>
          <h3>기본 정보</h3>
          <dl><div><dt>작업 화주</dt><dd>{selected.shipperName}</dd></div><div><dt>구분</dt><dd>{H.boxTitle[selected.kind]}</dd></div><div><dt>만료일</dt><dd>{fmtDate(selected.expires_on)}</dd></div></dl>
          <h3>확인할 사항</h3><Detail a={selected} shipper={selected.shipperName} />
        </aside>}
        </div>
      </div>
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

    </div>
  );
}
