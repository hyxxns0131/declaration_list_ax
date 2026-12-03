"use client";
// 예전 ② 서류 대조·검수 화면 주소(/history/review/). 단계를 줄여(HS 요청 12/01) 서류끼리 다른 칸은
// 완성된 검역 리스트(/history/)에서 고른다. 예전 링크가 깨지지 않게 그쪽으로 보낸다(?row= 는 그대로 넘김). 담당: KHS
import { useRouter } from "next/navigation";
import { useEffect } from "react";

export default function ReviewRedirect() {
  const router = useRouter();
  useEffect(() => {
    router.replace(`/history/${window.location.search}`);
  }, [router]);
  return null;
}
