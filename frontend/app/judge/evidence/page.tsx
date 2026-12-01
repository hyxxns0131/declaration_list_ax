"use client";
// 탭 4 › 판단 근거 — 12/01 LSY 결정으로 없앰. 판단 근거는 신고건 묶음 화면에서 제품을 누르면 아래에 열리고([근거]로 후보 고르기),
// 이 자리에는 품목사항 내려받기(/judge/item-sheet/)가 들어간다. 사이드바(lib/nav.ts, PM 파일)가 바뀔 때까지 이 주소로 오면 그리로 보낸다.
// 담당: LSY
import { useRouter } from "next/navigation";
import { useEffect } from "react";

import { colors, font } from "@/components/ui/tokens";
import { JUDGE } from "@/lib/text/judge";

export default function JudgeEvidenceMoved() {
  const router = useRouter();
  useEffect(() => {
    router.replace("/judge/item-sheet/");
  }, [router]);
  return <p style={{ color: colors.muted, fontSize: font.sm }}>{JUDGE.evidencePage.moved}</p>;
}
