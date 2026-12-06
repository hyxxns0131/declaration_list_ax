"use client";
// 옛 주소(12/06 탭 간소화): 검역 리스트 표 → 검역 신고 리스트 › ① 전체 등록 사항. ?row= 는 그대로 넘겨 그 행의 서류 대조 서랍을 연다. 담당: KHS
import { Redirect } from "@/components/ui/Redirect";

export default function HistoryPage() {
  return <Redirect to="/judge/" keepQuery />;
}
