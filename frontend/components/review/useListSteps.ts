"use client";
// 단계 표시줄·사이드바 단계 표시가 같이 쓰는 GET /history/steps. 서류 올리기·새로고침·검수 저장 뒤
// notifyListChanged()로 다시 읽는다. 담당: KHS (검역 리스트 탭 0단계)
import { useEffect, useState } from "react";

import { getSteps } from "@/lib/api/history";
import type { ListSteps } from "@/lib/types/history";

const CHANGED = "dl-list-changed";

export function notifyListChanged(): void {
  window.dispatchEvent(new Event(CHANGED));
}

export function useListSteps(shipperId: string): ListSteps | null {
  const [data, setData] = useState<ListSteps | null>(null);
  useEffect(() => {
    if (!shipperId) return;
    let alive = true;
    const load = () =>
      getSteps(shipperId)
        .then((d) => alive && setData(d))
        .catch(() => alive && setData(null));
    load();
    window.addEventListener(CHANGED, load);
    return () => {
      alive = false;
      window.removeEventListener(CHANGED, load);
    };
  }, [shipperId]);
  return data;
}

// AI로 화주 설정하기: 화주 설정 [저장] 뒤 첫 선적서류를 검역 리스트로 가져오는 진행(12/12 HS "자동으로 프론트까지 떠야").
// 화주 설정 창(ShipperManager)이 알리고, 검역 신고 리스트 맨 위 서류 불러오기 줄(DocImportBar)이 안내를 띄우고 끝나면 표를 다시 읽는다.
const FIRST_IMPORT = "dl-first-import";

export interface FirstImportEvent {
  shipperId: string;
  state: "start" | "done" | "failed";
  text: string;
}

export function notifyFirstImport(detail: FirstImportEvent): void {
  window.dispatchEvent(new CustomEvent<FirstImportEvent>(FIRST_IMPORT, { detail }));
}

export function onFirstImport(fn: (e: FirstImportEvent) => void): () => void {
  const h = (e: Event) => fn((e as CustomEvent<FirstImportEvent>).detail);
  window.addEventListener(FIRST_IMPORT, h);
  return () => window.removeEventListener(FIRST_IMPORT, h);
}
