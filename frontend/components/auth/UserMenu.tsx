"use client";
// 오른쪽 위: 연결 배지 + 이름(회색) + 파란 동그라미 머리글자 + 로그아웃 (DESIGN 2장·8장). 담당: KHS
// 12/06 탭 간소화: 예전 탭 5 연결 설정 대신 이름 쪽에 마우스를 올리면(또는 배지를 누르면) 연결 상태 창이 뜬다.
// 창은 마지막 검사 결과만 읽고(새 검사 안 함), [연결 검사]를 누를 때만 실제로 접속해 본다. 자세한 설정은 /connections/.
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";

import { Button } from "@/components/ui/Button";
import { colors, font, space } from "@/components/ui/tokens";
import { checkConnections, connections, logout } from "@/lib/api/core";
import { T } from "@/lib/text/common";
import type { Connections } from "@/lib/types/core";

const C = T.conn;

/** onBand: 예전 홈 파랑 띠 위(흰 글자). 지금은 쓰지 않음 */
export function UserMenu({ name, onBand = false }: { name: string; onBand?: boolean }) {
  const [data, setData] = useState<Connections | null>(null);
  const [show, setShow] = useState(false);
  const [busy, setBusy] = useState(false);
  const hide = useRef<number | null>(null);

  const load = useCallback(() => {
    connections()
      .then(setData)
      .catch(() => setData(null));
  }, []);
  useEffect(load, [load]);

  const onLogout = async () => {
    await logout();
    window.location.href = "/login/";
  };
  const check = async () => {
    setBusy(true);
    try {
      setData(await checkConnections());
    } catch {
      load();
    } finally {
      setBusy(false);
    }
  };
  // 마우스가 창으로 옮겨 가는 동안 닫히지 않게 잠깐 기다린다
  const enter = () => {
    if (hide.current) window.clearTimeout(hide.current);
    setShow(true);
  };
  const leave = () => {
    hide.current = window.setTimeout(() => setShow(false), 250);
  };

  const rows = data?.rows ?? [];
  const ok = rows.filter((r) => r.last?.state === "ok").length;
  const allOk = rows.length > 0 && ok === rows.length;
  const lastAt = rows
    .map((r) => r.last?.checked_at ?? "")
    .filter(Boolean)
    .sort()
    .pop();

  return (
    <span
      style={{ position: "relative", display: "flex", gap: space.sm + 4, alignItems: "center", color: onBand ? "rgba(255, 255, 255, 0.9)" : colors.muted }}
      onMouseEnter={enter}
      onMouseLeave={leave}
    >
      {data && (
        <button
          type="button"
          onClick={() => setShow((v) => !v)}
          aria-expanded={show}
          style={{
            border: 0,
            borderRadius: 999,
            padding: "3px 10px",
            fontSize: font.sm,
            fontWeight: 700,
            cursor: "pointer",
            background: allOk ? colors.okSoft : colors.pillWarnSoft,
            color: allOk ? colors.ok : colors.edited,
            whiteSpace: "nowrap",
          }}
        >
          ● {C.badge(ok, rows.length)}
        </button>
      )}
      <TimelineButton onHover={() => setShow(false)} />
      <span style={{ whiteSpace: "nowrap", cursor: "default" }}>{name}</span>
      <span
        aria-hidden
        style={{
          width: 36,
          height: 36,
          borderRadius: "50%",
          background: onBand ? "#fff" : colors.primary,
          color: onBand ? colors.homeAccent : "#fff",
          display: "grid",
          placeItems: "center",
          fontWeight: 700,
          fontSize: font.md,
          flexShrink: 0,
        }}
      >
        {name.trim().charAt(0) || "?"}
      </span>
      <Button small variant="ghost" onClick={onLogout} style={onBand ? { color: "#fff" } : undefined}>
        {T.logout}
      </Button>
      {show && data && (
        <div
          role="dialog"
          aria-label={C.title(ok, rows.length)}
          style={{
            position: "absolute",
            top: "calc(100% + 8px)",
            right: 0,
            zIndex: 40,
            width: 340,
            background: colors.bg,
            color: colors.text,
            borderRadius: 12,
            boxShadow: "0 12px 32px rgba(15, 23, 42, 0.18)",
            padding: space.md,
            fontSize: font.sm,
          }}
        >
          <div style={{ fontWeight: 800, fontSize: font.md, marginBottom: space.sm }}>{C.title(ok, rows.length)}</div>
          {rows.map((r) => {
            const st = r.last?.state;
            const good = st === "ok";
            return (
              <div
                key={r.key}
                title={r.last?.message || r.config_reason}
                style={{ display: "flex", justifyContent: "space-between", gap: space.sm, padding: "5px 0", borderBottom: `1px solid ${colors.border}` }}
              >
                <span style={{ whiteSpace: "nowrap" }}>{r.label}</span>
                <span style={{ color: good ? colors.ok : st ? colors.mismatch : colors.muted, whiteSpace: "nowrap", overflow: "hidden", textOverflow: "ellipsis" }}>
                  {good ? `● ${C.ok}` : st ? `○ ${C.off}${r.last?.message ? ` · ${r.last.message}` : ""}` : `○ ${C.never}`}
                </span>
              </div>
            );
          })}
          <div style={{ display: "flex", gap: space.sm, marginTop: space.sm }}>
            <Button small variant="primary" disabled={busy} onClick={check}>
              {busy ? C.checking : C.check}
            </Button>
            <Link href="/connections/" onClick={() => setShow(false)} style={{ alignSelf: "center", color: colors.primary, textDecoration: "none", fontWeight: 600 }}>
              {C.open}
            </Link>
          </div>
          {lastAt && <div style={{ color: colors.muted, marginTop: space.xs }}>{C.last(lastAt.replace("T", " ").slice(0, 16))}</div>}
        </div>
      )}
    </span>
  );
}

/** 규칙 타임라인(= 규칙 버전 보기) 버튼. 연결 배지와 사용자 이름 사이(HS 12/10). 이 버튼에 마우스를 올리면 연결 창은 닫는다 */
function TimelineButton({ onHover }: { onHover: () => void }) {
  const pathname = usePathname() ?? "";
  const on = pathname.startsWith("/settings/versions");
  const [hover, setHover] = useState(false);
  // 연한 파랑 캡슐 + 파란 테두리·은은한 그림자, 파란 기록 아이콘·› + 남색 굵은 글자(HS 12/10 시안). 마우스를 올리거나 지금 화면이면 조금 진하게
  const strong = hover || on;
  return (
    <Link
      href="/settings/versions/"
      title={T.ruleTimeline.hint}
      aria-current={on ? "page" : undefined}
      className="rule-timeline-btn"
      onMouseEnter={() => {
        setHover(true);
        onHover();
      }}
      onMouseLeave={() => setHover(false)}
      style={{
        display: "inline-flex",
        alignItems: "center",
        gap: 6,
        padding: "5px 12px 5px 11px",
        borderRadius: 999,
        border: `1px solid ${strong ? "#8db8ef" : "#b8d3f6"}`,
        background: strong ? "#dfecff" : "#eef5ff",
        boxShadow: strong ? "0 3px 10px rgba(40, 117, 219, 0.2)" : "0 2px 8px rgba(40, 117, 219, 0.12)",
        color: "#0e2245",
        fontSize: font.sm,
        fontWeight: 700,
        lineHeight: 1.2,
        textDecoration: "none",
        whiteSpace: "nowrap",
        transition: "background-color 120ms ease, border-color 120ms ease, box-shadow 120ms ease",
      }}
    >
      <svg width={15} height={15} viewBox="0 0 24 24" fill="none" stroke="#1f6fe0" strokeWidth={2.2} strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" focusable="false" style={{ flex: "none" }}>
        <path d="M3 12a9 9 0 1 0 9-9 9.75 9.75 0 0 0-6.74 2.74L3 8" />
        <path d="M3 3v5h5" />
        <path d="M12 7v5l4 2" />
      </svg>
      {T.ruleTimeline.label}
      <svg width={12} height={12} viewBox="0 0 24 24" fill="none" stroke="#1f6fe0" strokeWidth={2.6} strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" focusable="false" style={{ flex: "none", marginLeft: 2 }}>
        <path d="m9 18 6-6-6-6" />
      </svg>
    </Link>
  );
}
