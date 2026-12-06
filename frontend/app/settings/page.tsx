"use client";
// 옛 주소(12/06 탭 간소화): 기업 설정 탭을 없앰. 화주 고르기·추가·설정은 왼쪽 사이드바 화주 목록(이름 · ⚙ · ＋)에서 한다.
// 규칙 설정(/settings/rules/)·규칙 버전 보기(/settings/versions/) 주소는 그대로 남는다. 담당: KHS
import { Redirect } from "@/components/ui/Redirect";

export default function SettingsMoved() {
  return <Redirect to="/" />;
}
