"use client";
// 배포 서버가 드라이브 서류를 다시 읽는 동안 오른쪽 아래 진행 표시 + 끝날 때까지 한 단계씩 부르기(HS 요청 12/13). 담당: KHS
// 이 PC에서는 서버가 needed=false를 돌려줘 아무것도 그리지 않는다. 다 읽으면 화면을 새로 연다(표를 다시 읽게).
import { useEffect, useRef, useState } from "react";

import { colors, font, space } from "@/components/ui/tokens";
import { driveReloadStatus, driveReloadStep, type DriveReload as State } from "@/lib/api/reader";
import { useShipper } from "@/lib/hooks/useShipper";
import { DRIVE_RELOAD as T } from "@/lib/text/reader";

export function DriveReload() {
  const { shipperId } = useShipper();
  const [state, setState] = useState<State | null>(null);
  const [error, setError] = useState("");
  const [tries, setTries] = useState(0);
  const running = useRef("");

  useEffect(() => {
    if (!shipperId || running.current === shipperId) return;
    let stop = false;
    running.current = shipperId;
    setError("");
    (async () => {
      try {
        let s = await driveReloadStatus(shipperId);
        if (!s.needed) return;
        setState(s);
        let worked = false;
        while (!stop && s.needed && !s.finished) {
          s = await driveReloadStep(shipperId);
          worked = true;
          setState(s);
        }
        if (!stop && worked) window.location.reload();
      } catch (e: unknown) {
        if (!stop) setError(e instanceof Error ? e.message : String(e));
      } finally {
        if (running.current === shipperId) running.current = "";
      }
    })();
    return () => {
      stop = true;
    };
  }, [shipperId, tries]);

  if (!state || (!state.needed && !error) || (state.finished && !error)) return null;
  return (
    <div
      role="status"
      style={{
        position: "fixed",
        right: space.lg,
        bottom: space.lg,
        zIndex: 50,
        maxWidth: 360,
        padding: `${space.sm}px ${space.md}px`,
        background: colors.surface,
        border: `1px solid ${error ? colors.mismatch : colors.border}`,
        borderRadius: 10,
        boxShadow: "0 6px 20px rgba(30, 42, 68, 0.12)",
        fontSize: font.sm,
        color: colors.text,
      }}
    >
      <strong>{error ? T.failed : T.reading(state.done, state.total)}</strong>
      <div style={{ color: colors.muted, marginTop: 4 }}>{error || T.note}</div>
      {error && (
        <button type="button" onClick={() => setTries((n) => n + 1)} style={{ marginTop: 6 }}>
          {T.retry}
        </button>
      )}
    </div>
  );
}
