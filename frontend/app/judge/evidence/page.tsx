"use client";
// 탭 4 › 판단 근거 — 12/01 LSY 결정으로 없앰. 판단 근거는 신고건 묶음 화면에서 제품을 누르면 아래에 열리고([근거]로 후보 고르기),
// 직접 고치기는 탭 5 최종 확인에서 한다. 사이드바 메뉴(lib/nav.ts)는 PM(KHS) 파일이라 빠질 때까지 이 주소로 오면 신고건 묶음으로 보낸다.
// 담당: LSY
import { useRouter } from "next/navigation";
import { useEffect } from "react";

import { colors, font } from "@/components/ui/tokens";
import { JUDGE } from "@/lib/text/judge";

export default function JudgeEvidenceMoved() {
  const router = useRouter();
  useEffect(() => {
    router.replace("/judge/");
  }, [router]);
  return <p style={{ color: colors.muted, fontSize: font.sm }}>{JUDGE.evidencePage.moved}</p>;
}
