"use client";
// 탭 1. 만료 알림 (첫 화면, 12/06 팀 회의 탭 간소화: 예전 홈 자리). 배치만 한다. 담당: KHS
// 위: 1개월 이내 / 1~3개월 × 해외제조업소 코드 · 정밀검사 실적 4칸(전체 화주). 메일 보내기는 없앰(HS 결정 12/06)
// 화면을 열면 화주마다 구글 드라이브에서 새 수입신고서·시험성적서를 자동으로 가져온다(HS 요청 12/06, 10분에 1번)
// 아래(지금 고른 화주): 왼쪽 해외제조업소 코드 자세히(예전 탭 2 해외제조업소 코드) | 오른쪽 정밀검사 실적 자세히(예전 탭 2 실적 현황)
import { useEffect, useRef, useState } from "react";

import { ExpiryGrid } from "@/components/registry/ExpiryGrid";
import { FactoryCodeTable } from "@/components/registry/FactoryCodeTable";
import { RecordsPanel } from "@/components/registry/RecordsPanel";
import { Button } from "@/components/ui/Button";
import { Card, PageHeader } from "@/components/ui/Card";
import { EmptyState, Notice } from "@/components/ui/StateBox";
import { colors, font, space } from "@/components/ui/tokens";
import { driveImportRegistry, refreshFactories } from "@/lib/api/registry";
import type { DriveImportOut } from "@/lib/api/registry";
import { useShipper } from "@/lib/hooks/useShipper";
import { REGISTRY } from "@/lib/text/registry";

const H = REGISTRY.home;
const AUTO_KEY = "registry_drive_auto_at";
const AUTO_EVERY_MS = 10 * 60 * 1000; // 드라이브 훑기에 화주당 20~30초 걸려 화면을 열 때마다가 아니라 10분에 1번

/** 화면을 열면 화주마다 드라이브에서 새 것만 가져오고(이미 가져온 파일은 건너뜀), 새 서류가 있으면 식약처 만료일도 채운다 */
function useDriveAutoImport(onDone: () => void): string {
  const { shippers } = useShipper();
  const [status, setStatus] = useState("");
  const started = useRef(false);
  const ids = shippers.map((s) => s.shipper_id).join(",");
  useEffect(() => {
    if (!ids || started.current) return;
    const last = Number(sessionStorage.getItem(AUTO_KEY) || 0);
    if (Date.now() - last < AUTO_EVERY_MS) return;
    started.current = true;
    sessionStorage.setItem(AUTO_KEY, String(Date.now()));
    const name = (id: string) => shippers.find((s) => s.shipper_id === id)?.display_name ?? id;
    const failed: DriveImportOut = { ok: false, reason: "서버 오류" };
    setStatus(H.driveChecking);
    void Promise.all(
      ids.split(",").map((id) =>
        driveImportRegistry(id)
          .then((o) => ({ id, o }))
          .catch(() => ({ id, o: failed })),
      ),
    ).then(async (outs) => {
      const added = outs.reduce((n, { o }) => n + (o.ok ? (o.new ?? 0) : 0), 0);
      if (added) await refreshFactories().catch(() => undefined);
      const per = outs.map(({ id, o }) => `${name(id)} ${o.ok ? (o.new ?? 0) : "-"}`).join(" · ");
      const fails = outs.filter(({ o }) => !o.ok).map(({ id, o }) => `${name(id)}: ${o.reason ?? ""}`);
      setStatus(H.driveDone(added, per, fails.join(" / ")));
      onDone();
    });
    // shippers 배열은 매번 새로 만들어질 수 있어 id 목록으로만 판단한다
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [ids]);
  return status;
}

export default function AlertsHomePage() {
  const { shipperId, shipperName, chosen } = useShipper();
  const [reloadKey, setReloadKey] = useState(0);
  const [msg, setMsg] = useState("");
  const [busy, setBusy] = useState(false);
  const bump = () => setReloadKey((k) => k + 1);
  const driveStatus = useDriveAutoImport(bump);

  // 만료일 빈 코드 → 수입식품정보마루 만료일(예전 해외제조업소 코드 화면 버튼 그대로)
  const refresh = () => {
    setBusy(true);
    setMsg("식약처 사이트에서 만료일 가져오는 중…");
    refreshFactories()
      .then((o) =>
        setMsg(
          `만료일 채움 ${o.filled.length}개` +
            (o.fixed?.length ? ` · 코드 숫자가 하나 더 읽힌 것 ${o.fixed.length}개(사이트 코드로 찾음, 확인 필요): ${o.fixed.map((f) => `${f.code}→${f.site_code}`).join(", ")}` : "") +
            (o.by_name?.length ? ` · 코드로 못 찾아 업소명으로 찾음 ${o.by_name.length}개(확인 필요): ${o.by_name.map((f) => `${f.code}→${f.site_code}`).join(", ")}` : "") +
            (o.failed.length ? ` · 못 찾음 ${o.failed.length}개(업소명으로 찾기·직접 입력): ${o.failed.slice(0, 5).join(", ")}` : ""),
        ),
      )
      .catch(() => setMsg("가져오지 못함: 서버 오류"))
      .finally(() => {
        setBusy(false);
        bump();
      });
  };

  const half = { display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(480px, 1fr))", gap: space.md, alignItems: "start" } as const;
  const title = { margin: `0 0 ${space.sm}px`, fontSize: font.lg, fontWeight: 800, color: colors.heading } as const;

  return (
    <div>
      <PageHeader title={REGISTRY.alertsTitle} sub={H.sub} />
      {driveStatus && <Notice>{driveStatus}</Notice>}
      <ExpiryGrid reloadKey={reloadKey} />

      <div style={{ display: "flex", alignItems: "center", gap: space.sm, color: colors.muted, fontSize: font.sm, margin: `${space.lg}px 0 ${space.md}px` }}>
        <span style={{ flex: 1, borderTop: `1px dashed ${colors.border}` }} />▼ {H.below(chosen ? shipperName : "-")}
        <span style={{ flex: 1, borderTop: `1px dashed ${colors.border}` }} />
      </div>

      {!chosen || !shipperId ? (
        <Card>
          <EmptyState text={H.pick} />
        </Card>
      ) : (
        <div style={half}>
          <Card>
            <div style={{ display: "flex", alignItems: "center", gap: space.sm }}>
              <h2 style={title}>{H.factoryDetail}</h2>
              <span style={{ marginLeft: "auto" }}>
                <Button small disabled={busy} onClick={refresh}>
                  식약처에서 만료일 가져오기
                </Button>
              </span>
            </div>
            {msg && <Notice>{msg}</Notice>}
            <div style={{ overflowX: "auto" }}>
              <FactoryCodeTable shipperId={shipperId} reloadKey={reloadKey} onChanged={bump} />
            </div>
          </Card>
          <Card>
            <h2 style={title}>{H.recordDetail}</h2>
            <RecordsPanel shipperId={shipperId} reloadKey={reloadKey} />
          </Card>
        </div>
      )}
    </div>
  );
}
