"use client";
// 만료 알림 탭 › 실적 관리(HS 요청 12/07): 정밀검사 실적을 엑셀처럼 보고 고친다(첫 화면 '정밀검사 실적 자세히'와 같은 부품). 담당: KHS
// 예전(12/06까지) 이 주소는 만료 알림(/)으로 넘겼다.
import { RecordSheetPanel } from "@/components/registry/RecordSheetPanel";
import { Card, PageHeader } from "@/components/ui/Card";
import { EmptyState } from "@/components/ui/StateBox";
import { useShipper } from "@/lib/hooks/useShipper";
import { REGISTRY } from "@/lib/text/registry";

const S = REGISTRY.recordSheet;

export default function RecordManagePage() {
  const { shipperId, chosen } = useShipper();
  return (
    <div>
      <PageHeader title={S.title} sub={S.sub} />
      <Card>{!chosen || !shipperId ? <EmptyState text={S.pick} /> : <RecordSheetPanel shipperId={shipperId} />}</Card>
    </div>
  );
}
