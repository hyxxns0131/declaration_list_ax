"use client";
// 탭 1. 기업 설정 › 규칙 버전 보기 (⑤, AGENTS 5-6, 12/03). 읽기 전용. 담당: JUJ
// 사이드바 메뉴는 lib/nav.ts(KHS)에 추가 요청 중 — 그 전에는 규칙 설정 화면의 링크로 들어온다.
import Link from "next/link";
import { RuleVersionViewer } from "@/components/settings/RuleVersionViewer";
import { PageHeader } from "@/components/ui/Card";
import { ShipperSelect } from "@/components/ui/ShipperSelect";
import { EmptyState, ErrorLine, Skeleton } from "@/components/ui/StateBox";
import { useShipper } from "@/lib/hooks/useShipper";
import { SETTINGS } from "@/lib/text/settings";

export default function RuleVersionsPage() {
  const { shippers, shipperId, setShipperId, loaded, error, reload } =
    useShipper();
  return (
    <div style={{ maxWidth: 1140, margin: "0 auto" }}>
      <PageHeader
        title={SETTINGS.versions.title}
        sub={SETTINGS.versions.sub}
        actions={
          <>
            <ShipperSelect
              shippers={shippers}
              value={shipperId}
              onChange={setShipperId}
            />
            <Link href="/settings/rules/">{SETTINGS.versions.backToRules}</Link>
          </>
        }
      />
      {!loaded && <Skeleton lines={4} />}
      {loaded && Boolean(error) && (
        <ErrorLine error={error} onRetry={() => void reload()} />
      )}
      {loaded && !error && !shipperId && (
        <EmptyState text={SETTINGS.versions.pickShipper} />
      )}
      {loaded && !error && shipperId && (
        <RuleVersionViewer key={shipperId} shipperId={shipperId} />
      )}
    </div>
  );
}
