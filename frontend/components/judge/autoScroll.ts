// 엑셀처럼: 칸을 끌어 고르다가 표 끝(또는 밖)에 가면 그 방향으로 표가 저절로 움직이고 선택도 계속 늘어난다(12/09 LSY).
// 검역이력·전체 등록 사항·품목사항 표가 같이 쓴다. 끄는 중인지와 칸을 넘겨 주는 함수만 받는다(표 구조와 무관).
import { useEffect, useRef, type RefObject } from "react";

import {
  scrollParent,
  stickyLeft,
  stickyTop,
} from "@/components/judge/keepInView";

const EDGE = 32; // 가장자리에서 이만큼 안쪽부터 움직임(px)
const MAX_STEP = 40; // 한 번(약 1/60초)에 최대 이동(px). 멀리 나갈수록 빨리

function step(d: number): number {
  // d: 가장자리 안쪽 EDGE선에서 얼마나 넘어갔나(px, 양수만)
  return d <= 0 ? 0 : Math.min(MAX_STEP, Math.ceil(d / 4));
}

export function useDragAutoScroll(
  tableRef: RefObject<HTMLTableElement | null>,
  isDragging: () => boolean,
  onCell: (r: number, c: number) => void,
): void {
  const live = useRef({ isDragging, onCell });
  live.current = { isDragging, onCell };
  useEffect(() => {
    let x = 0;
    let y = 0;
    let frame = 0;
    const tick = () => {
      frame = 0;
      const table = tableRef.current;
      if (!table || !live.current.isDragging()) return;
      const first = table.querySelector<HTMLElement>("tbody td[data-r]");
      if (!first) return;
      const box = scrollParent(first);
      const b = box
        ? box.getBoundingClientRect()
        : {
            top: 0,
            left: 0,
            bottom: window.innerHeight,
            right: window.innerWidth,
          };
      // 고정 머리글·고정 칸 밑은 보이지 않는 곳으로 본다
      const top = b.top + stickyTop(first);
      const lastSticky = [...(first.parentElement?.children ?? [])]
        .filter((c) => getComputedStyle(c).position === "sticky")
        .pop() as HTMLElement | undefined;
      const left =
        b.left +
        (lastSticky ? stickyLeft(lastSticky) + lastSticky.offsetWidth : 0);
      const dy = step(y - (b.bottom - EDGE)) - step(top + EDGE - y);
      const dx = step(x - (b.right - EDGE)) - step(left + EDGE - x);
      if (!dx && !dy) return;
      if (box) {
        box.scrollTop += dy;
        box.scrollLeft += dx;
      } else window.scrollBy(dx, dy);
      // 마우스 자리(표 보이는 곳 안으로 당김)의 칸까지 선택 늘리기
      const px = Math.min(Math.max(x, left + 2), b.right - 2);
      const py = Math.min(Math.max(y, top + 2), b.bottom - 2);
      const td = document
        .elementFromPoint(px, py)
        ?.closest<HTMLElement>("td[data-r]");
      if (td && td.closest("table") === table)
        live.current.onCell(Number(td.dataset.r), Number(td.dataset.c));
      frame = requestAnimationFrame(tick);
    };
    const move = (e: globalThis.MouseEvent) => {
      x = e.clientX;
      y = e.clientY;
      if (!frame && e.buttons === 1 && live.current.isDragging())
        frame = requestAnimationFrame(tick);
    };
    window.addEventListener("mousemove", move);
    return () => {
      window.removeEventListener("mousemove", move);
      if (frame) cancelAnimationFrame(frame);
    };
  }, [tableRef]);
}
