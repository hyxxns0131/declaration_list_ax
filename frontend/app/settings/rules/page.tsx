"use client";
// 탭 1. 기업 설정 › 규칙 설정 (DESIGN 7장). 본문은 화주관리 팝업과 같은 ShipperManager를 쓴다(피드백 12/02).
// 상단 '기업 설정' 탭은 숨겼지만 이 주소(/settings/rules/)는 그대로 열린다(기존 링크 유지). 담당: JUJ
import Link from "next/link";
import { ShipperManager } from "@/components/settings/ShipperManager";
import { PageHeader } from "@/components/ui/Card";
import { SETTINGS } from "@/lib/text/settings";

export default function SettingsPage() {
  return (
    // 가운데 정렬 + 최대 너비, 왼쪽 화주 목록 · 오른쪽 규칙 영역 (UI 개편 11/26, 프로토타입 화면 구조)
    <div style={{ maxWidth: 1140, margin: "0 auto" }}>
      <PageHeader
        title={SETTINGS.title}
        sub={SETTINGS.sub}
        actions={<Link href="/settings/versions/">{SETTINGS.versions.open}</Link>}
      />
      <ShipperManager />
    </div>
  );
}
