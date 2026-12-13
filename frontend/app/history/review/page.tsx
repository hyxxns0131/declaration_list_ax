"use client";
// 예전 ② 서류 대조·검수 화면 주소(/history/review/). 단계를 줄여(HS 요청 12/01) 서류끼리 다른 칸은
// 검역 신고 리스트 › ① 전체 등록 사항(/judge/)에서 고른다(12/06). 예전 링크가 깨지지 않게 그쪽으로 보낸다(?row= 는 그대로 넘김). 담당: KHS
import { useRouter } from "next/navigation";
import { useEffect } from "react";

export default function ReviewRedirect() {
  const router = useRouter();
  useEffect(() => {
    router.replace(`/judge/${window.location.search}`);
  }, [router]);
  return null;
}
