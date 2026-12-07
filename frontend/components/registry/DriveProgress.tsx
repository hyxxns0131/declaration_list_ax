"use client";
// 드라이브 가져오기 진행 표시: 단계 표시(어디까지 왔나) + 그 단계 안 진행 바(파일 n/m). 담당: LSY (12/07)
// 체감 대기 시간 줄이기 — 끝이 보이게. 파일 이름은 화주명이 섞일 수 있어 보이지 않고 숫자만.
import { useEffect, useState } from "react";

import { colors, font, space } from "@/components/ui/tokens";
import { getDriveProgress, type DriveProgress as Prog } from "@/lib/api/registry";
import { HOME } from "@/lib/text/home";

const P = HOME.importBar.progress;

export type DriveStep = { key: string; label: string };

export function DriveProgress({
  shipperId,
  steps,
  current,
  done: finished = false,
  onClose,
  local = null,
}: {
  shipperId: string;
  steps: DriveStep[];
  current: string;
  /** 모두 끝남 → 단계 모두 ✓ + '다 됐어요' (12/07) */
  done?: boolean;
  onClose?: () => void;
  /** 화면이 직접 세는 진행(선적서류 폴더 n/m, 12/07) — 있으면 서버 숫자 대신 */
  local?: { done: number; total: number } | null;
}) {
  const [prog, setProg] = useState<Prog | null>(null);
  // 화면을 옮겼다 돌아오면 이 화면은 진행 중인 줄 모른다 → 서버에 아직 돌고 있으면 그 단계로 보여 준다(12/07)
  const [serverStage, setServerStage] = useState("");
  useEffect(() => {
    if (current || finished) {
      setServerStage("");
      return;
    }
    let stop = false;
    const tick = () =>
      getDriveProgress(shipperId)
        .then((p) => {
          if (stop) return;
          setServerStage(p.stage);
          setProg(p.stage ? p : null);
        })
        .catch(() => undefined);
    void tick();
    const id = window.setInterval(() => void tick(), 2000);
    return () => {
      stop = true;
      window.clearInterval(id);
    };
  }, [shipperId, current, finished]);
  useEffect(() => {
    if (!current || current === "inbox") {
      setProg(null);
      return;
    }
    let stop = false;
    const tick = () =>
      getDriveProgress(shipperId)
        .then((p) => !stop && setProg(p))
        .catch(() => undefined); // 진행 숫자는 보조 — 못 읽어도 단계 표시는 그대로
    void tick();
    const id = window.setInterval(() => void tick(), 1000);
    return () => {
      stop = true;
      window.clearInterval(id);
    };
  }, [shipperId, current]);

  const fromServer = !current && serverStage ? "decl" : "";
  const now = current || fromServer;
  if (!now && !finished) return null;
  const at = finished ? steps.length : steps.findIndex((s) => s.key === now);
  const total = local ? local.total : prog?.stage ? prog.total : 0;
  const done = local ? local.done : prog?.stage ? Math.min(prog.done, total) : 0;
  const pct = total > 0 ? Math.round((done / total) * 100) : 0;
  const label = local ? P.folders : prog?.stage ? P.stage[prog.stage] : "";

  return (
    <div
      role="status"
      aria-live="polite"
      title={finished ? undefined : P.title}
      style={{ marginTop: space.sm, padding: `6px ${space.sm}px`, background: colors.bgSubtle, border: `1px solid ${colors.border}`, borderRadius: 10, display: "flex", alignItems: "center", gap: space.md, flexWrap: "wrap" }}
    >
      <ol style={{ listStyle: "none", margin: 0, padding: 0, display: "flex", alignItems: "center", gap: space.xs, flexWrap: "wrap" }}>
        {steps.map((s, i) => {
          const state = i < at ? "done" : i === at ? "now" : "next";
          const dot = {
            done: { bg: colors.primary, fg: "#fff", bd: colors.primary },
            now: { bg: colors.primarySoft, fg: colors.brand, bd: colors.primary },
            next: { bg: colors.bg, fg: colors.muted, bd: colors.border },
          }[state];
          return (
            <li key={s.key} aria-label={`${s.label}${P.state[state]}`} style={{ display: "flex", alignItems: "center", gap: space.xs }}>
              {i > 0 && <span aria-hidden style={{ width: 24, height: 2, background: i <= at ? colors.primary : colors.border }} />}
              <span
                aria-hidden
                style={{ width: 20, height: 20, borderRadius: "50%", display: "inline-flex", alignItems: "center", justifyContent: "center", fontSize: 11, fontWeight: 700, background: dot.bg, color: dot.fg, border: `1.5px solid ${dot.bd}` }}
              >
                {state === "done" ? "✓" : i + 1}
              </span>
              <span style={{ fontSize: font.sm, color: state === "next" ? colors.muted : colors.text, fontWeight: state === "now" ? 600 : 400 }}>
                {s.label}
              </span>
            </li>
          );
        })}
      </ol>
      {finished && (
        <span style={{ fontSize: font.sm, color: colors.ok, fontWeight: 600 }}>
          ✓ {P.finished}
        </span>
      )}
      {finished && onClose && (
        <button type="button" onClick={onClose} aria-label={P.close} style={{ marginLeft: "auto", border: 0, background: "none", color: colors.muted, cursor: "pointer", fontSize: font.md }}>
          ×
        </button>
      )}
      {!finished && (
        <div style={{ display: "flex", alignItems: "center", gap: space.sm }}>
          <div style={{ width: 160, height: 6, background: colors.border, borderRadius: 999, overflow: "hidden" }}>
            <div
              // 숫자를 모를 때(선적서류 단계·목록 확인 중)는 왔다 갔다 하는 바(12/07)
              style={{
                width: total > 0 ? `${pct}%` : "30%",
                height: "100%",
                background: colors.primary,
                borderRadius: 999,
                transition: "width .4s",
                animation: total > 0 ? undefined : "driveProgressSlide 1.2s ease-in-out infinite alternate",
              }}
            />
          </div>
          <div style={{ fontSize: font.sm, color: colors.muted, whiteSpace: "nowrap" }}>{total > 0 ? P.count(label, done, total) : now === "inbox" ? P.shipping : P.preparing}</div>
          <style>{"@keyframes driveProgressSlide{from{margin-left:0}to{margin-left:70%}}"}</style>
        </div>
      )}
    </div>
  );
}
