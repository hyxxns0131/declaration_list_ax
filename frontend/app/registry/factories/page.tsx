"use client";
// 탭 2. 서류 등록·만료 알림 › 해외제조업소 코드 (DESIGN 6-2, A2-5). 배치만 한다. 담당: YHS
import { useState } from "react";

import { FactoryCodeTable } from "@/components/registry/FactoryCodeTable";
import { Button } from "@/components/ui/Button";
import { Card, PageHeader } from "@/components/ui/Card";
import { space } from "@/components/ui/tokens";
import { refreshFactories } from "@/lib/api/registry";
import { useShipper } from "@/lib/hooks/useShipper";
import { REGISTRY } from "@/lib/text/registry";

export default function FactoriesPage() {
  // 화주는 사이드바에서만 바꾼다(12/04). 제목에 지금 화주를 보인다
  const { shippers, shipperId } = useShipper();
  const shipperName = shippers.find((s) => s.shipper_id === shipperId)?.display_name ?? shipperId;
  const [reloadKey, setReloadKey] = useState(0);
  const [msg, setMsg] = useState("");
  const [busy, setBusy] = useState(false);
  // 만료일 빈 코드 → 수입식품정보마루 만료일(12/04). 숫자가 하나 더 읽힌 코드는 하나씩 빼서 다시 찾음
  const refresh = () => {
    setBusy(true);
    setMsg("식약처 사이트에서 만료일 가져오는 중…");
    refreshFactories()
      .then((o) =>
        setMsg(
          `만료일 채움 ${o.filled.length}개` +
            (o.fixed?.length
              ? ` · 코드 숫자가 하나 더 읽힌 것 ${o.fixed.length}개(사이트 코드로 찾음, 확인 필요): ${o.fixed.map((f) => `${f.code}→${f.site_code}`).join(", ")}`
              : "") +
            (o.by_name?.length
              ? ` · 코드로 못 찾아 업소명으로 찾음 ${o.by_name.length}개(확인 필요): ${o.by_name.map((f) => `${f.code}→${f.site_code}`).join(", ")}`
              : "") +
            (o.failed.length ? ` · 못 찾음 ${o.failed.length}개(업소명으로 찾기·직접 입력): ${o.failed.slice(0, 5).join(", ")}` : ""),
        ),
      )
      .catch(() => setMsg("가져오지 못함: 서버 오류"))
      .finally(() => {
        setBusy(false);
        setReloadKey((k) => k + 1);
      });
  };
  return (
    <div>
      <PageHeader
        title={shipperName ? `${REGISTRY.factories.title} · ${shipperName}` : REGISTRY.factories.title}
        sub={REGISTRY.factoriesSub}
        actions={
          <Button disabled={busy} onClick={refresh}>
            식약처에서 만료일 가져오기
          </Button>
        }
      />
      {msg && <p style={{ margin: `0 0 ${space.sm}px`, fontSize: 13 }}>{msg}</p>}
      <Card>
        <FactoryCodeTable shipperId={shipperId} reloadKey={reloadKey} onChanged={() => setReloadKey((k) => k + 1)} />
      </Card>
    </div>
  );
}
