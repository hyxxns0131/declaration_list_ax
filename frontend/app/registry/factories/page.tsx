"use client";
// 탭 2. 서류 등록·만료 알림 › 해외제조업소 코드 (DESIGN 6-2, A2-5). 배치만 한다. 담당: YHS
import { useState } from "react";

import { FactoryCodeTable } from "@/components/registry/FactoryCodeTable";
import { Button } from "@/components/ui/Button";
import { Card, PageHeader } from "@/components/ui/Card";
import { space } from "@/components/ui/tokens";
import { refreshFactories } from "@/lib/api/registry";
import { REGISTRY } from "@/lib/text/registry";

export default function FactoriesPage() {
  const [reloadKey, setReloadKey] = useState(0);
  const [msg, setMsg] = useState("");
  const [busy, setBusy] = useState(false);
  // 등록일 빈 코드 → 수입식품정보마루 등록(승인)일(google-test 전용, 12/04)
  const refresh = () => {
    setBusy(true);
    setMsg("식약처 사이트에서 등록일 가져오는 중…");
    refreshFactories()
      .then((o) =>
        setMsg(
          `등록일 채움 ${o.filled.length}개` +
            (o.failed.length ? `, 못 찾음 ${o.failed.length}개(직접 입력 필요): ${o.failed.slice(0, 5).join(", ")}` : ""),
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
        title={REGISTRY.factories.title}
        sub={REGISTRY.factoriesSub}
        actions={
          <Button disabled={busy} onClick={refresh}>
            식약처에서 등록일 가져오기
          </Button>
        }
      />
      {msg && <p style={{ margin: `0 0 ${space.sm}px`, fontSize: 13 }}>{msg}</p>}
      <Card>
        <FactoryCodeTable reloadKey={reloadKey} onChanged={() => setReloadKey((k) => k + 1)} />
      </Card>
    </div>
  );
}
