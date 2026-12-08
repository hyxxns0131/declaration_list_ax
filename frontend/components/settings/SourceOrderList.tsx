"use client";
// 재질 판단 근거 순서(material_source_order) 세로 목록 — 손잡이를 잡고 위아래로 끌어 순서를 바꾼다(12/08). 담당: JUJ
// - 키보드: 손잡이에 초점을 두고 ↑·↓(맨 위·맨 아래는 Home·End). 바뀐 순위는 화면 읽기 프로그램에도 알린다.
// - [기본 순서로 돌아가기]: 선택 화주의 저장소 기본(default.json + 저장소 화주 파일, 화면 저장 값 제외)의 순서. 기본에 없는 자료는 넣지 않는다.
// - 순서를 바꾸는 것만 한다(자료를 빼지 않음). 이미 저장된 값에 없는 자료는 아래 '쓰지 않는 자료'로 그대로 두고, [순서에 넣기]로만 넣는다.
// - 화면 편집 값만 바꾼다. 실제 저장은 위 [저장] → 저장 확인 팝업. 값은 판단(a3 resolve)에 그대로 전달되는 목록이다.
import { useRef, useState, type KeyboardEvent, type PointerEvent } from "react";

import { Button } from "@/components/ui/Button";
import { colors, font, radius, space } from "@/components/ui/tokens";
import { SETTINGS } from "@/lib/text/settings";
import type { RuleOption } from "@/lib/types/settings";

const T = SETTINGS.sourceOrder;
const CIRCLED = ["①", "②", "③", "④", "⑤", "⑥", "⑦", "⑧", "⑨"];

/** from번째를 slot(0..길이, 그 자리 앞)으로 옮긴 새 목록 */
export function moveTo(list: string[], from: number, slot: number): string[] {
  const to = slot > from ? slot - 1 : slot;
  if (to === from || from < 0 || from >= list.length) return list;
  const next = list.slice();
  const [item] = next.splice(from, 1);
  next.splice(to, 0, item);
  return next;
}

export function SourceOrderList({
  label,
  options,
  value,
  defaultOrder,
  onChange,
}: {
  label: string;
  options: RuleOption[];
  value: string[];
  /** 선택 화주의 저장소 기본 순서(없으면 버튼을 끈다) */
  defaultOrder: string[] | null;
  onChange: (next: string[]) => void;
}) {
  const known = new Set(options.map((o) => String(o.value)));
  const list = value.filter((v) => known.has(v));
  const unused = options
    .map((o) => String(o.value))
    .filter((v) => !list.includes(v));
  const nameOf = (v: string) =>
    options.find((o) => String(o.value) === v)?.label ?? v;
  const base = defaultOrder ? defaultOrder.filter((v) => known.has(v)) : null;
  const isBase =
    base !== null &&
    base.length === list.length &&
    base.every((v, i) => list[i] === v);

  const items = useRef<(HTMLLIElement | null)[]>([]);
  const handles = useRef<(HTMLButtonElement | null)[]>([]);
  const [drag, setDrag] = useState<{ from: number; slot: number } | null>(null);
  const [said, setSaid] = useState("");

  const commit = (from: number, slot: number) => {
    const next = moveTo(list, from, slot);
    if (next === list) return;
    onChange(next);
    const v = list[from];
    const n = next.indexOf(v) + 1;
    setSaid(T.moved(nameOf(v), n, next.length));
    requestAnimationFrame(() => handles.current[n - 1]?.focus());
  };

  const slotAt = (y: number) => {
    let slot = list.length;
    for (let i = 0; i < list.length; i++) {
      const r = items.current[i]?.getBoundingClientRect();
      if (r && y < r.top + r.height / 2) {
        slot = i;
        break;
      }
    }
    return slot;
  };

  const onDown = (i: number) => (e: PointerEvent<HTMLButtonElement>) => {
    if (e.button !== 0) return;
    e.preventDefault();
    e.currentTarget.setPointerCapture(e.pointerId);
    setDrag({ from: i, slot: i });
  };
  const onMove = (e: PointerEvent<HTMLButtonElement>) => {
    if (!drag) return;
    const slot = slotAt(e.clientY);
    if (slot !== drag.slot) setDrag({ ...drag, slot });
  };
  const onUp = () => {
    if (!drag) return;
    const { from, slot } = drag;
    setDrag(null);
    commit(from, slot);
  };
  const onKey = (i: number) => (e: KeyboardEvent<HTMLButtonElement>) => {
    const slot =
      e.key === "ArrowUp"
        ? i - 1
        : e.key === "ArrowDown"
          ? i + 2
          : e.key === "Home"
            ? 0
            : e.key === "End"
              ? list.length
              : null;
    if (slot === null) return;
    e.preventDefault();
    if (slot < 0 || slot > list.length) return;
    commit(i, slot);
  };

  // 끌고 있을 때 '여기에 놓임' 줄을 그릴 자리(제자리면 그리지 않음)
  const showSlot =
    drag && drag.slot !== drag.from && drag.slot !== drag.from + 1
      ? drag.slot
      : null;
  const line = (
    <li
      aria-hidden
      data-testid="source-order-drop"
      style={{
        listStyle: "none",
        height: 0,
        borderTop: `3px solid ${colors.primary}`,
        margin: `-2px 0`,
        borderRadius: 2,
      }}
    />
  );

  return (
    <div
      style={{
        display: "flex",
        flexDirection: "column",
        gap: space.sm,
        width: "100%",
        maxWidth: 420,
      }}
    >
      {list.length === 0 && (
        <span style={{ fontSize: font.sm, color: colors.muted }}>
          {T.empty}
        </span>
      )}
      <ol
        aria-label={label}
        style={{
          margin: 0,
          padding: 0,
          display: "flex",
          flexDirection: "column",
          gap: space.xs,
        }}
      >
        {list.map((v, i) => (
          <SlotItem key={v} before={showSlot === i ? line : null}>
            <li
              ref={(el) => {
                items.current[i] = el;
              }}
              data-testid="source-order-item"
              data-value={v}
              style={{
                listStyle: "none",
                display: "flex",
                alignItems: "center",
                gap: space.sm,
                padding: `${space.xs + 2}px ${space.sm}px`,
                border: `1px solid ${drag?.from === i ? colors.primary : colors.border}`,
                borderRadius: radius,
                background: drag?.from === i ? colors.primarySoft : colors.bg,
                opacity: drag?.from === i ? 0.7 : 1,
                userSelect: "none",
              }}
            >
              <button
                type="button"
                ref={(el) => {
                  handles.current[i] = el;
                }}
                aria-label={T.handle(nameOf(v), i + 1, list.length)}
                title={T.handleTitle}
                onPointerDown={onDown(i)}
                onPointerMove={onMove}
                onPointerUp={onUp}
                onPointerCancel={() => setDrag(null)}
                onKeyDown={onKey(i)}
                style={{
                  border: "none",
                  background: "transparent",
                  cursor: drag ? "grabbing" : "grab",
                  padding: `0 ${space.xs}px`,
                  fontSize: font.lg,
                  lineHeight: 1,
                  color: colors.muted,
                  touchAction: "none",
                }}
              >
                ⠿
              </button>
              <span
                aria-hidden
                data-testid="source-order-rank"
                style={{
                  minWidth: "1.4em",
                  fontWeight: 700,
                  color: colors.primary,
                }}
              >
                {CIRCLED[i] ?? `${i + 1}.`}
              </span>
              <span>{nameOf(v)}</span>
            </li>
          </SlotItem>
        ))}
        {showSlot === list.length && line}
      </ol>
      {unused.length > 0 && (
        <div
          style={{
            fontSize: font.sm,
            color: colors.muted,
            display: "flex",
            flexWrap: "wrap",
            gap: space.sm,
            alignItems: "center",
          }}
        >
          <span>{T.unused}</span>
          {unused.map((v) => (
            <Button
              key={v}
              small
              onClick={() => onChange([...list, v])}
              aria-label={T.addAria(nameOf(v))}
            >
              {T.add(nameOf(v))}
            </Button>
          ))}
        </div>
      )}
      <div
        style={{
          display: "flex",
          alignItems: "center",
          gap: space.sm,
          flexWrap: "wrap",
        }}
      >
        <Button
          small
          onClick={() => base && onChange(base)}
          disabled={base === null || isBase}
        >
          {T.reset}
        </Button>
        <span style={{ fontSize: font.sm, color: colors.muted }}>
          {base === null
            ? T.noDefault
            : T.defaultIs(base.map(nameOf).join(" → ") || T.none)}
        </span>
      </div>
      <span
        role="status"
        aria-live="polite"
        style={{ position: "absolute", left: -9999 }}
      >
        {said}
      </span>
    </div>
  );
}

function SlotItem({
  before,
  children,
}: {
  before: React.ReactNode;
  children: React.ReactNode;
}) {
  return (
    <>
      {before}
      {children}
    </>
  );
}
