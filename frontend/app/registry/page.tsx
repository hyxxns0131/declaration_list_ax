"use client";
// 옛 주소(12/06 탭 간소화): 예전 탭 2 서류 등록·만료 알림 → 첫 화면 만료 알림(/). 실적·해외제조업소 코드 자세히는 그 아래에,
// 수입신고서·성적서 올리기·드라이브 가져오기는 검역 신고 리스트 › ① 전체 등록 사항 맨 위에 있다. 담당: KHS
import { Redirect } from "@/components/ui/Redirect";

export default function RegistryMoved() {
  return <Redirect to="/" />;
}
