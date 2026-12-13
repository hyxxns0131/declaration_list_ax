// 화면 길잡이: 위 탭 2개(만료 알림 · 검역 신고 리스트)와 탭별 사이드바 메뉴. 경로·순서는 이 파일 한 곳에서만 정한다. 담당: KHS
// 탭 간소화(12/06 팀 회의, 계획 v2): 홈·기업 설정·서류 등록·검역 리스트·연결 설정 탭을 없애고 2개로 합침.
// 기업 설정 = 사이드바 화주 목록(⚙·＋), 연결 설정 = 사용자 이름에 마우스를 올리면 뜨는 창. 옛 주소는 새 자리로 넘긴다.
import { createElement, type ReactNode } from "react";

import { BellRingIcon, ClipboardListIcon, FileClockIcon, FileSpreadsheetIcon } from "@/components/ui/NavIcons";
import { T } from "@/lib/text/common";

export interface SideItem {
  href: string;
  label: string;
  icon: ReactNode; // 글자 하나 또는 그림(12/04 LSY: 품목사항 다운로드 그림)
  /** 단계 번호(쓰지 않음, 옛 검역 리스트 탭). 사이드바에 번호와 상태(✓·남은 수)를 작게 붙인다 */
  step?: number;
}

export interface Tab {
  key: "alerts" | "judge" | "none";
  href: string;
  label: string;
  side: SideItem[];
}

/** 첫 화면 = 만료 알림(12/06 회의: 홈 대신). 로그인 뒤·앱 이름 클릭은 여기로 간다 */
export const MAIN_PATH = "/";
/** 메인 작업 화면(표가 넓어야 해서 사이드바를 처음엔 접는다) */
export const WORK_PATH = "/judge/";

export const TABS: readonly Tab[] = [
  {
    // 탭 1. 만료 알림: 위 4칸(1개월 이내·1~3개월 × 해외제조업소 코드·정밀검사 실적) + 아래 자세히(코드 | 실적)
    key: "alerts",
    href: "/",
    label: T.tabs.alerts,
    // 실적 관리(HS 요청 12/07): 실적을 엑셀처럼 보고 고침 + 복사·엑셀·구글 시트
    side: [
      { href: "/", label: T.side.alerts.home, icon: createElement(BellRingIcon) },
      { href: "/registry/", label: T.side.alerts.records, icon: createElement(ClipboardListIcon) },
    ],
  },
  {
    // 탭 2. 검역 신고 리스트: ① 전체 등록 사항(서류 불러오기·대조·판단·근거) ② 검역이력 ③ 품목사항
    key: "judge",
    href: "/judge/",
    label: T.tabs.judge,
    side: [
      { href: "/judge/", label: T.side.judge.all, icon: "▦" },
      { href: "/judge/item-sheet/", label: T.side.itemSheet.all, icon: createElement(FileClockIcon) },
      // 검역이력에서 체크한 같은 신고건 행 → 품목사항(유니패스 양식)
      { href: "/judge/items/", label: T.side.judge.items, icon: createElement(FileSpreadsheetIcon) },
    ],
  },
];

/** 탭에 없는 화면(연결 설정·규칙 설정·규칙 버전): 위 탭은 아무것도 강조하지 않는다 */
const NO_TAB: Tab = { key: "none", href: "", label: "", side: [] };

const norm = (p: string) => (p.endsWith("/") ? p : `${p}/`);

/** 지금 경로가 속한 탭. 만료 알림은 "/"만. 탭에 없는 화면은 NO_TAB */
export function currentTab(pathname: string): Tab {
  const p = norm(pathname);
  if (p === "/" || p.startsWith("/registry/")) return TABS[0];
  return TABS.find((t) => t.href !== "/" && p.startsWith(t.href)) ?? NO_TAB;
}

/** 사이드바 메뉴 중 지금 경로(가장 긴 일치). */
export function isSideActive(pathname: string, tab: Tab, href: string): boolean {
  const p = norm(pathname);
  const best = tab.side
    .filter((s) => p.startsWith(s.href))
    .sort((a, b) => b.href.length - a.href.length)[0];
  return best?.href === href;
}
