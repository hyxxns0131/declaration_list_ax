"use client";
// 표를 엑셀처럼 (피드백 11/30): 칸 고르기, Tab·Enter·방향키 이동, Shift로 범위, Ctrl+C로 복사(엑셀에 그대로 붙여 넣기 = 탭·줄바꿈).
// 값을 바꾸지는 않는다(값 수정은 칸의 [근거·수정] → JudgeEvidence). F2 = 그 칸의 [근거·수정] 열기. 담당: LSY
import { keepInView } from "@/components/judge/keepInView";
import { useCallback, useEffect, useRef, useState } from "react";
import type { KeyboardEvent, MouseEvent } from "react";

type Pos = { r: number; c: number };

export function toTsv(values: string[][]): string {
  // 엑셀 붙여 넣기 형식: 칸은 탭, 줄은 줄바꿈. 칸 안의 탭·줄바꿈은 띄어쓰기로
  return values.map((row) => row.map((v) => v.replace(/[\t\r\n]+/g, " ")).join("\t")).join("\n");
}

export function useSheetGrid(values: string[][], onEdit?: (pos: Pos) => void) {
  const ref = useRef<HTMLTableElement | null>(null);
  const [cur, setCur] = useState<Pos | null>(null);
  const [anchor, setAnchor] = useState<Pos | null>(null);
  const [copied, setCopied] = useState(false);
  const dragging = useRef(false); // 마우스로 끌어 범위 고르기(12/03)
  useEffect(() => {
    const up = () => {
      dragging.current = false;
    };
    window.addEventListener("mouseup", up);
    return () => window.removeEventListener("mouseup", up);
  }, []);
  const moving = useRef(false); // 키보드로 옮길 때 focus 이벤트가 범위 시작점을 다시 잡지 않게
  const rows = values.length;
  const cols = rows ? Math.max(...values.map((r) => r.length)) : 0;

  const focus = useCallback((p: Pos) => {
    // 바로 아래 칸만(표 안에 펼친 다른 표가 있어도 그 칸은 고르지 않게)
    const el = ref.current?.querySelector<HTMLElement>(`:scope > tbody > tr > [data-r="${p.r}"][data-c="${p.c}"]`);
    el?.focus({ preventScroll: true });
    keepInView(el);
  }, []);

  const go = (p: Pos, extend: boolean) => {
    const next = { r: Math.max(0, Math.min(rows - 1, p.r)), c: Math.max(0, Math.min(cols - 1, p.c)) };
    setCur(next);
    if (!extend) setAnchor(next);
    moving.current = true;
    focus(next);
    moving.current = false;
  };

  const range = () => {
    if (!cur) return null;
    const a = anchor ?? cur;
    return { r1: Math.min(a.r, cur.r), r2: Math.max(a.r, cur.r), c1: Math.min(a.c, cur.c), c2: Math.max(a.c, cur.c) };
  };

  const selected = (r: number, c: number) => {
    const g = range();
    return !!g && r >= g.r1 && r <= g.r2 && c >= g.c1 && c <= g.c2;
  };

  const copy = async () => {
    const g = range();
    if (!g) return;
    const text = toTsv(values.slice(g.r1, g.r2 + 1).map((row) => row.slice(g.c1, g.c2 + 1)));
    try {
      await navigator.clipboard.writeText(text);
    } catch {
      // 클립보드 권한이 없으면 숨은 글상자로 복사
      const ta = document.createElement("textarea");
      ta.value = text;
      document.body.appendChild(ta);
      ta.select();
      document.execCommand("copy");
      ta.remove();
    }
    setCopied(true);
    window.setTimeout(() => setCopied(false), 1200);
  };

  const onKeyDown = (e: KeyboardEvent<HTMLTableElement>) => {
    if (!cur) return;
    // 안쪽 표(펼친 신고건 행 표)에서 올라온 키는 그 표가 처리한다
    if ((e.target as HTMLElement).closest("table") !== ref.current) return;
    const mod = e.ctrlKey || e.metaKey;
    if (mod && e.key.toLowerCase() === "c") {
      e.preventDefault();
      void copy();
      return;
    }
    if (mod && e.key.toLowerCase() === "a") {
      e.preventDefault();
      setAnchor({ r: 0, c: 0 });
      setCur({ r: rows - 1, c: cols - 1 });
      return;
    }
    if (e.key === "F2" && onEdit) {
      e.preventDefault();
      onEdit(cur);
      return;
    }
    const moves: Record<string, Pos> = {
      ArrowUp: { r: cur.r - 1, c: cur.c },
      ArrowDown: { r: cur.r + 1, c: cur.c },
      ArrowLeft: { r: cur.r, c: cur.c - 1 },
      ArrowRight: { r: cur.r, c: cur.c + 1 },
    };
    if (moves[e.key]) {
      e.preventDefault();
      go(moves[e.key], e.shiftKey);
    } else if (e.key === "Tab") {
      // 엑셀처럼: 오른쪽으로, 끝이면 다음 줄 처음(Shift+Tab은 거꾸로). 표 끝에서는 원래 Tab으로 빠져나감
      const lastCell = cur.r === rows - 1 && cur.c === cols - 1;
      const firstCell = cur.r === 0 && cur.c === 0;
      if ((!e.shiftKey && lastCell) || (e.shiftKey && firstCell)) return;
      e.preventDefault();
      const step = e.shiftKey ? -1 : 1;
      let { r, c } = cur;
      c += step;
      if (c >= cols) [r, c] = [r + 1, 0];
      if (c < 0) [r, c] = [r - 1, cols - 1];
      go({ r, c }, false);
    } else if (e.key === "Enter") {
      e.preventDefault();
      go({ r: cur.r + (e.shiftKey ? -1 : 1), c: cur.c }, false);
    } else if (e.key === "Escape") {
      setAnchor(cur);
    }
  };

  const cellProps = (r: number, c: number) => ({
    tabIndex: cur ? (cur.r === r && cur.c === c ? 0 : -1) : r === 0 && c === 0 ? 0 : -1,
    "data-r": r,
    "data-c": c,
    "aria-selected": selected(r, c),
    onMouseDown: (e: MouseEvent<HTMLElement>) => {
      // 칸 안의 버튼(근거·수정, 제품명)은 그대로 동작
      if ((e.target as HTMLElement).closest("button,input,a")) return;
      dragging.current = true;
      if (e.shiftKey && cur) {
        e.preventDefault();
        setCur({ r, c });
      } else {
        setCur({ r, c });
        setAnchor({ r, c });
      }
    },
    onMouseEnter: (e: MouseEvent<HTMLElement>) => {
      if (!dragging.current || e.buttons !== 1) return;
      if (!cur || cur.r !== r || cur.c !== c) setCur({ r, c });
    },
    onFocus: () => {
      if (moving.current) return;
      if (!cur || cur.r !== r || cur.c !== c) {
        setCur({ r, c });
        setAnchor({ r, c });
      }
    },
  });

  return { ref, onKeyDown, cellProps, selected, copied, cur };
}
