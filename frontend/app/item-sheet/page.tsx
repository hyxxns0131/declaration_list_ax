"use client";
// 옛 주소(/item-sheet/) — 12/02 위쪽 탭 '5. 품목사항 엑셀'을 빼면서 화면은 탭 4 › 품목사항 내려받기(/judge/item-sheet/)로 옮김.
// 북마크·예전 링크로 들어와도 깨지지 않게 그리로 보낸다. 담당: LSY
import { useRouter } from "next/navigation";
import { useEffect } from "react";

import { colors, font } from "@/components/ui/tokens";
import { JUDGE } from "@/lib/text/judge";

export default function ItemSheetMoved() {
  const router = useRouter();
  useEffect(() => {
    router.replace("/judge/item-sheet/");
  }, [router]);
  return <p style={{ color: colors.muted, fontSize: font.sm }}>{JUDGE.itemSheetPage.moved}</p>;
}
