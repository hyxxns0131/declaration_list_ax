"use client";
// 옛 주소를 새 자리로 보내는 작은 부품(12/06 탭 간소화). 북마크·예전 링크가 깨지지 않게 한다. 담당: KHS
import { useRouter } from "next/navigation";
import { useEffect } from "react";

import { colors, font } from "@/components/ui/tokens";

export function Redirect({ to, keepQuery = false }: { to: string; keepQuery?: boolean }) {
  const router = useRouter();
  useEffect(() => {
    router.replace(keepQuery ? `${to}${window.location.search}` : to);
  }, [router, to, keepQuery]);
  return <p style={{ color: colors.muted, fontSize: font.sm }}>화면이 옮겨졌습니다. 새 자리로 이동하는 중…</p>;
}
