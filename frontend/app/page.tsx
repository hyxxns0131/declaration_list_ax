"use client";
// 탭 1. 만료 알림 (첫 화면, 12/06 팀 회의 탭 간소화: 예전 홈 자리). 배치만 한다. 담당: KHS
// 맨 위: 확인 안 한 공전 개정 알림(있을 때만, HS 요청 12/08)
// 위: 1개월 이내 / 1~3개월 × 해외제조업소 코드 · 정밀검사 실적 4칸(전체 화주). 메일 보내기는 없앰(HS 결정 12/06)
// [드라이브에서 가져오기] 버튼을 눌렀을 때만 화주마다 구글 드라이브에서 가져오고 식약처 만료일도 채운다(HS 요청 12/07, 자동 가져오기 없앰)
// 아래(지금 고른 화주): 왼쪽 해외제조업소 코드 자세히(예전 탭 2 해외제조업소 코드) | 오른쪽 정밀검사 실적 자세히(예전 탭 2 실적 현황)
import { useEffect, useState } from "react";

import { ExpiryGrid } from "@/components/registry/ExpiryGrid";
import { FactoryCodeTable } from "@/components/registry/FactoryCodeTable";
import { LawAlertBanner } from "@/components/registry/LawWatchButton";
import { RecordsPanel } from "@/components/registry/RecordsPanel";
import { Button } from "@/components/ui/Button";
import { Card, PageHeader } from "@/components/ui/Card";
import { DriveLogo } from "@/components/ui/DriveLogo";
import { EmptyState, Notice } from "@/components/ui/StateBox";
import { colors, font, space } from "@/components/ui/tokens";
import { driveImportRegistry, fillRecordBlanks, refreshFactories } from "@/lib/api/registry";
import type { DriveImportOut } from "@/lib/api/registry";
import { useShipper } from "@/lib/hooks/useShipper";
import { REGISTRY } from "@/lib/text/registry";

const H = REGISTRY.home;

/** [드라이브에서 가져오기](HS 요청 12/07: 자동으로 하면 구글 API를 많이 써서 버튼을 눌렀을 때만).
 *  화주마다 드라이브에서 새 수입신고서·시험성적서를 가져오고(이미 가져온 파일은 건너뜀), 이어서 식약처 만료일도 채운다 */
function useDriveImport(onDone: () => void): { run: () => void; busy: boolean; status: string; step: number; added: number; warning: boolean } {
  const { shippers } = useShipper();
  const [status, setStatus] = useState("");
  const [busy, setBusy] = useState(false);
  const [step, setStep] = useState(-1);
  const [addedCount, setAddedCount] = useState(0);
  const [warning, setWarning] = useState(false);
  const run = () => {
    const ids = shippers.map((s) => s.shipper_id);
    if (!ids.length || busy) return;
    const name = (id: string) => shippers.find((s) => s.shipper_id === id)?.display_name ?? id;
    const failed: DriveImportOut = { ok: false, reason: "서버 오류" };
    setBusy(true);
    setStep(0);
    setWarning(false);
    setAddedCount(0);
    setStatus(H.driveChecking);
    void Promise.all(
      ids.map((id) =>
        driveImportRegistry(id)
          .then((o) => ({ id, o }))
          .catch(() => ({ id, o: failed })),
      ),
    )
      .then(async (outs) => {
        const added = outs.reduce((n, { o }) => n + (o.ok ? (o.new ?? 0) : 0), 0);
        setAddedCount(added);
        setWarning(outs.some(({ o }) => !o.ok));
        setStep(1);
        const per = outs.map(({ id, o }) => `${name(id)} ${o.ok ? (o.new ?? 0) : "-"}`).join(" · ");
        const fails = outs.filter(({ o }) => !o.ok).map(({ id, o }) => `${name(id)}: ${o.reason ?? ""}`);
        const drive = H.driveDone(added, per, fails.join(" / "));
        setStatus(`${drive} · ${H.mfdsChecking}`);
        const mfds = await refreshFactories()
          .then((o) => { if (o.failed.length) setWarning(true); return H.mfdsDone(o.filled.length, o.failed.length); })
          .catch(() => { setWarning(true); return H.mfdsFail; });
        setStep(2);
        // 실적 빈 칸(신청일 = 유니패스, 검체 재질·색상 = 검역이력)도 같이 채운다(HS 12/07). 실패해도 가져오기는 끝난 것
        const fills = await Promise.all(ids.map((id) => fillRecordBlanks(id).catch(() => null)));
        if (fills.some((o) => o === null)) setWarning(true);
        const n = fills.reduce((k, o) => k + (o ? Object.keys(o.filled).length : 0), 0);
        setStatus([drive, mfds, n ? REGISTRY.recordSheet.filled(n) : ""].filter(Boolean).join(" · "));
      })
      .finally(() => {
        setStep(3);
        setBusy(false);
        onDone();
      });
  };
  return { run, busy, status, step, added: addedCount, warning };
}

export default function AlertsHomePage() {
  const { shipperId, shipperName, chosen } = useShipper();
  const [reloadKey, setReloadKey] = useState(0);
  const [msg, setMsg] = useState("");
  const [busy, setBusy] = useState(false);
  const bump = () => setReloadKey((k) => k + 1);
  const drive = useDriveImport(bump);
  const [showToast, setShowToast] = useState(false);
  useEffect(() => {
    if (drive.busy || drive.step !== 3) { setShowToast(false); return; }
    setShowToast(true);
    const timer = window.setTimeout(() => setShowToast(false), 7000);
    return () => window.clearTimeout(timer);
  }, [drive.busy, drive.step]);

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

  const half = { display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(min(100%, 480px), 1fr))", gap: space.md, alignItems: "start" } as const;
  const title = { margin: `0 0 ${space.sm}px`, fontSize: font.lg, fontWeight: 800, color: colors.heading } as const;

  return (
    <div className="alerts-home">
      <div className="alerts-hero">
      <PageHeader
        title={REGISTRY.alertsTitle}
        sub={H.sub}
        actions={
          <Button variant="primary" disabled={drive.busy || busy} onClick={drive.run} title={H.driveHint}>
            <span style={{ display: "inline-flex", alignItems: "center", gap: 8 }}>
              <DriveLogo />
              {drive.busy ? H.driveBusy : H.driveButton}
            </span>
          </Button>
        }
      />
      </div>
      {drive.step >= 0 && <section className="drive-progress" aria-label="가져오기 진행" aria-busy={drive.busy}>
        <ol>{["서류 확인·반영", "만료일 조회", "빈칸 보완", "완료"].map((label, index) => <li key={label} className={drive.step > index || (!drive.busy && index === 3) ? "done" : drive.step === index ? "active" : ""} aria-current={drive.step === index ? "step" : undefined}><span aria-hidden>{drive.step > index || (!drive.busy && index === 3) ? "✓" : index + 1}</span>{label}</li>)}</ol>
        <p role="status">{drive.status}</p>
      </section>}
      {showToast && <div className={`drive-toast ${drive.warning ? "warning" : ""}`} role="status"><span>{drive.warning ? "일부 확인 필요" : "가져오기 완료"} · {drive.added}건 반영</span><button type="button" aria-label="완료 알림 닫기" onClick={() => setShowToast(false)}>×</button></div>}
      <LawAlertBanner />
      <ExpiryGrid reloadKey={reloadKey} />

      <div style={{ display: "flex", alignItems: "center", gap: space.sm, color: colors.muted, fontSize: font.sm, margin: `${space.lg}px 0 ${space.md}px` }}>
        {H.below(chosen ? shipperName : "-")}
      </div>

      {!chosen || !shipperId ? (
        <Card>
          <EmptyState text={H.pick} />
        </Card>
      ) : (
        <div className="alerts-details" style={half}>
          <Card>
            <div style={{ display: "flex", alignItems: "center", gap: space.sm }}>
              <h2 style={title}>{H.factoryDetail}</h2>
              <span style={{ marginLeft: "auto" }}>
                <Button small disabled={busy || drive.busy} onClick={refresh}>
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
