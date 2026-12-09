// 엑셀처럼: 방향키·Tab으로 옮긴 칸이 고정 머리글·고정 칸 밑에 숨지 않게 표를 같이 움직인다(12/08 LSY, 기업 피드백).
// 검역이력·품목사항·실적 관리 표가 같이 쓴다. 칸 요소만 받는다(표 구조와 무관).

export function scrollParent(el: HTMLElement): HTMLElement | null {
  for (let p = el.parentElement; p; p = p.parentElement) {
    const s = getComputedStyle(p);
    if (/(auto|scroll)/.test(s.overflowY + s.overflowX) && (p.scrollHeight > p.clientHeight || p.scrollWidth > p.clientWidth)) return p;
  }
  return null;
}

/** 이 칸 앞(왼쪽)에 있는 고정(sticky) 칸들의 너비 합 */
export function stickyLeft(cell: HTMLElement): number {
  let w = 0;
  for (let c = cell.previousElementSibling as HTMLElement | null; c; c = c.previousElementSibling as HTMLElement | null) {
    if (getComputedStyle(c).position === "sticky") w += c.offsetWidth;
  }
  return w;
}

/** 표 머리글이 고정이면 그 높이 */
export function stickyTop(cell: HTMLElement): number {
  const head = cell.closest("table")?.querySelector("thead");
  const th = head?.querySelector("th");
  return th && getComputedStyle(th).position === "sticky" ? head!.offsetHeight : 0;
}

export function keepInView(cell: HTMLElement | null | undefined): void {
  if (!cell) return;
  const box = scrollParent(cell);
  const r = cell.getBoundingClientRect();
  const top = stickyTop(cell);
  const left = getComputedStyle(cell).position === "sticky" ? 0 : stickyLeft(cell);
  if (box) {
    const b = box.getBoundingClientRect();
    if (r.top < b.top + top) box.scrollTop -= b.top + top - r.top;
    else if (r.bottom > b.bottom) box.scrollTop += r.bottom - b.bottom;
    if (r.left < b.left + left) box.scrollLeft -= b.left + left - r.left;
    else if (r.right > b.right) box.scrollLeft += r.right - b.right;
  }
  // 표가 화면(페이지) 스크롤 안에 있으면 화면도 맞춘다
  const r2 = cell.getBoundingClientRect();
  if (r2.top < top) window.scrollBy(0, r2.top - top);
  else if (r2.bottom > window.innerHeight) window.scrollBy(0, r2.bottom - window.innerHeight);
}
