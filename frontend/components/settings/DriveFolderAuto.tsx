"use client";
// 규칙 설정 › 접수: 드라이브 접수 폴더 자동 표시(12/02). 화주를 고르면 자기 가명 폴더(A사 → A기업)를 서버가 찾아 연결하고
// 바로 아래 항목을 보여 준다. 폴더 고르기·연결 버튼은 없다. 폴더·파일 ID는 오지 않고, 이름은 서버가 화주명을 가린 값.
// 화주명 목록이 없으면 실명을 가릴 수 없어 서버가 이름을 null로 보낸다(종류만). 담당: JUJ
import { useEffect, useState } from "react";

import { Button } from "@/components/ui/Button";
import { colors, font, radius, space } from "@/components/ui/tokens";
import { ApiError } from "@/lib/api/client";
import { getDriveFolder, type DriveFolderAuto as DriveResult } from "@/lib/api/settings";
import { SETTINGS } from "@/lib/text/settings";

const D = SETTINGS.drive;

type State = { status: "loading" } | { status: "error"; message: string } | { status: "ok"; data: DriveResult };

export function DriveFolderAuto({ shipperId }: { shipperId: string }) {
  const [state, setState] = useState<State>({ status: "loading" });
  const [tick, setTick] = useState(0);

  useEffect(() => {
    if (!shipperId) return;
    let alive = true; // 화주를 바꾼 뒤 늦게 온 응답은 버린다
    getDriveFolder(shipperId)
      .then((data) => {
        if (alive) setState({ status: "ok", data });
      })
      .catch((e: unknown) => {
        if (!alive) return;
        const code = e instanceof ApiError ? e.code : "";
        setState({ status: "error", message: D.errors[code] ?? D.errorDefault }); // 서버 메시지는 그대로 보이지 않는다
      });
    return () => {
      alive = false;
    };
  }, [shipperId, tick]);

  const reload = () => {
    setState({ status: "loading" });
    setTick((t) => t + 1);
  };

  const line = { fontSize: font.sm, color: colors.muted, marginTop: space.xs } as const;

  return (
    <div>
      <div style={{ display: "flex", alignItems: "center", gap: space.sm, flexWrap: "wrap" }}>
        <span>{SETTINGS.driveFolder}</span>
        {state.status === "loading" && <span style={{ color: colors.muted }}>{D.loading}</span>}
        {state.status === "ok" && state.data.status === "connected" && (
          <span role="status" style={{ fontWeight: 600, color: colors.text }}>
            {D.connected(state.data.label)}
          </span>
        )}
        {state.status !== "loading" && (
          <Button small onClick={reload}>
            {D.retry}
          </Button>
        )}
      </div>

      {state.status === "error" && (
        <div role="alert" style={line}>
          {state.message}
        </div>
      )}
      {state.status === "ok" && state.data.status === "not_found" && (
        <div role="alert" style={line}>
          {D.notFound(state.data.label)}
        </div>
      )}
      {state.status === "ok" && state.data.status === "ambiguous" && (
        <div role="alert" style={line}>
          {D.ambiguous(state.data.label)}
        </div>
      )}

      {state.status === "ok" && state.data.status === "connected" && (
        <div style={{ marginTop: space.sm }}>
          <div style={{ fontSize: font.sm, fontWeight: 600, color: colors.text }}>{D.itemsTitle}</div>
          {state.data.items.length === 0 ? (
            <div style={line}>{D.empty}</div>
          ) : (
            <ul
              style={{
                listStyle: "none",
                margin: `${space.xs}px 0 0`,
                padding: 0,
                border: `1px solid ${colors.border}`,
                borderRadius: radius,
                maxHeight: 320,
                overflowY: "auto",
              }}
            >
              {state.data.items.map((it, i) => (
                <li
                  key={`${it.kind}-${i}`}
                  style={{
                    display: "flex",
                    gap: space.sm,
                    // 깊이만큼 들여쓰기(화주 폴더 → 묶음 폴더 → 건별 폴더 → 서류)
                    padding: `${space.xs}px ${space.sm}px ${space.xs}px ${space.sm + (Math.max(it.depth, 1) - 1) * 18}px`,
                    borderTop: i === 0 ? "none" : `1px solid ${colors.line}`,
                    fontSize: font.sm,
                    background: it.kind === "folder" ? colors.bgSubtle : undefined,
                  }}
                >
                  <span style={{ minWidth: 64, color: colors.muted }}>{D.kinds[it.kind] ?? D.kinds.other}</span>
                  <span
                    style={{
                      minWidth: 0,
                      overflowWrap: "anywhere",
                      color: it.name ? colors.text : colors.muted,
                      fontWeight: it.kind === "folder" ? 600 : undefined,
                    }}
                  >
                    {it.name ?? D.hiddenName}
                  </span>
                </li>
              ))}
            </ul>
          )}
          {state.data.names_hidden && <div style={line}>{D.namesHidden}</div>}
          {state.data.truncated && <div style={line}>{D.truncated(state.data.items.length)}</div>}
        </div>
      )}

      <div style={line}>{D.note}</div>
    </div>
  );
}
