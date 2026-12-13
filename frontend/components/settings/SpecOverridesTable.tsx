"use client";

// 실적별 재질 구분 고정(record_spec_overrides) 관리 표 — 실적접수번호·모델명·재질·재질 구분. 담당: JUJ (12/07)
// 재질 구분 선택지는 판단 담당(LSY) API getSpecOptions(shipperId)의 value. label(공전 원문 구분)은 마우스를 올리면 보인다.
// 화주 설정 spec_option_exclude에 든 선택지는 목록에서만 빼고, 이미 저장된 값은 '기존 값'으로 그대로 보여 준다.
// 값은 화면 편집 상태만 바꾼다(저장은 위 [저장] → 저장 확인 팝업).
import { useEffect, useMemo, useState } from "react";

import { Button } from "@/components/ui/Button";
import { colors, font, radius, space } from "@/components/ui/tokens";
import { getSpecOptions, type SpecOption } from "@/lib/api/judge";
import { SETTINGS } from "@/lib/text/settings";
import type { SpecOverride } from "@/lib/types/settings";

const T = SETTINGS.specOverrides;
const CUSTOM = "__custom__";
const flat = (s: string) => s.replace(/\s+/g, "");
const emptyRow = (): SpecOverride => ({ record_no: "", model: "", material: "", spec: "" });

/** 백엔드 engine.spec_option_excluded와 같은 규칙: 뺄 글자(빈칸 무시)가 선택지 value에 들어 있으면 뺀다 */
export function isExcludedSpec(value: string, exclude: string[]): boolean {
  const v = flat(value);
  return exclude.some((w) => flat(w) !== "" && v.includes(flat(w)));
}

type Load = { state: "loading" } | { state: "ok"; source: string; options: SpecOption[] } | { state: "error" };

export function SpecOverridesTable({
  shipperId,
  value,
  exclude,
  maxRows = 200,
  label,
  onChange,
}: {
  shipperId: string;
  value: SpecOverride[];
  exclude: string[];
  maxRows?: number;
  label: string;
  onChange: (rows: SpecOverride[]) => void;
}) {
  const [load, setLoad] = useState<Load>({ state: "loading" });
  // '직접 입력'을 고른 줄(값이 비어 있어도 글자 칸을 보이게). 줄 번호 기준, 줄을 지우면 다시 맞춘다
  const [custom, setCustom] = useState<Set<number>>(new Set());

  useEffect(() => {
    let alive = true;
    setLoad({ state: "loading" });
    getSpecOptions(shipperId)
      .then((r) => alive && setLoad({ state: "ok", source: r.source, options: r.options }))
      .catch(() => alive && setLoad({ state: "error" }));
    return () => {
      alive = false;
    };
  }, [shipperId]);

  const all = load.state === "ok" ? load.options : [];
  const shown = useMemo(() => all.filter((o) => !isExcludedSpec(o.value, exclude)), [all, exclude]);
  const families = useMemo(() => [...new Set(shown.map((o) => o.family))], [shown]);
  const labelOf = (v: string) => all.find((o) => o.value === v)?.label ?? "";

  const rows = value;
  const dupKey = (r: SpecOverride) => [r.record_no, r.model, r.material].map((x) => flat(x).toLowerCase()).join("|");
  const dups = new Set(rows.map(dupKey).filter((k, i, a) => a.indexOf(k) !== i));

  const setRow = (i: number, patch: Partial<SpecOverride>) =>
    onChange(rows.map((r, j) => (j === i ? { ...r, ...patch } : r)));
  const removeRow = (i: number) => {
    onChange(rows.filter((_, j) => j !== i));
    setCustom(new Set([...custom].filter((j) => j !== i).map((j) => (j > i ? j - 1 : j))));
  };
  const addRow = () => onChange([...rows, emptyRow()]);

  const cell = { padding: `${space.xs}px ${space.xs + 2}px`, borderBottom: `1px solid ${colors.line}`, verticalAlign: "top" as const };
  const input = { width: "100%", padding: 3, boxSizing: "border-box" as const, font: "inherit" };

  return (
    <div style={{ width: "100%", maxWidth: 900 }}>
      <div style={{ overflowX: "auto", border: `1px solid ${colors.border}`, borderRadius: radius }}>
        <table aria-label={label} style={{ width: "100%", borderCollapse: "collapse", fontSize: font.sm }}>
          <thead>
            <tr style={{ background: colors.bgSubtle, textAlign: "left" }}>
              <th style={{ ...cell, width: "20%" }}>{T.colRecord}</th>
              <th style={{ ...cell, width: "18%" }}>
                {T.colModel} <span style={{ color: colors.muted, fontWeight: 400 }}>{T.optional}</span>
              </th>
              <th style={{ ...cell, width: "16%" }}>
                {T.colMaterial} <span style={{ color: colors.muted, fontWeight: 400 }}>{T.optional}</span>
              </th>
              <th style={cell}>{T.colSpec}</th>
              <th style={{ ...cell, width: 56 }}>
                <span style={{ position: "absolute", left: -9999 }}>{T.colAction}</span>
              </th>
            </tr>
          </thead>
          <tbody>
            {rows.length === 0 && (
              <tr>
                <td colSpan={5} style={{ ...cell, color: colors.muted, padding: space.md }}>
                  {T.empty}
                </td>
              </tr>
            )}
            {rows.map((r, i) => {
              const n = i + 1;
              const inShown = shown.some((o) => o.value === r.spec);
              const excludedSaved = r.spec !== "" && !inShown && all.some((o) => o.value === r.spec);
              const isCustom = custom.has(i) || (r.spec !== "" && !inShown && !excludedSaved);
              const selectValue = isCustom ? CUSTOM : r.spec;
              const hover = labelOf(r.spec);
              const problems = [
                !r.record_no.trim() && T.needRecord,
                !r.spec.trim() && T.needSpec,
                dups.has(dupKey(r)) && T.duplicate,
              ].filter(Boolean) as string[];
              return (
                <tr key={i} data-testid="spec-override-row">
                  <td style={cell}>
                    <input
                      style={input}
                      value={r.record_no}
                      maxLength={200}
                      placeholder={T.recordPlaceholder}
                      aria-label={T.aria(n, T.colRecord)}
                      onChange={(e) => setRow(i, { record_no: e.target.value })}
                    />
                  </td>
                  <td style={cell}>
                    <input
                      style={input}
                      value={r.model}
                      maxLength={200}
                      placeholder={T.allPlaceholder}
                      aria-label={T.aria(n, T.colModel)}
                      onChange={(e) => setRow(i, { model: e.target.value })}
                    />
                  </td>
                  <td style={cell}>
                    <input
                      style={input}
                      value={r.material}
                      maxLength={200}
                      placeholder={T.allPlaceholder}
                      aria-label={T.aria(n, T.colMaterial)}
                      onChange={(e) => setRow(i, { material: e.target.value })}
                    />
                  </td>
                  <td style={cell}>
                    <select
                      style={input}
                      value={selectValue}
                      title={hover || undefined}
                      aria-label={T.aria(n, T.colSpec)}
                      onChange={(e) => {
                        const v = e.target.value;
                        if (v === CUSTOM) {
                          setCustom(new Set(custom).add(i));
                          return; // 직접 입력: 지금 값은 그대로 두고 글자 칸을 연다
                        }
                        const next = new Set(custom);
                        next.delete(i);
                        setCustom(next);
                        setRow(i, { spec: v });
                      }}
                    >
                      <option value="">{T.pick}</option>
                      {excludedSaved && (
                        <option value={r.spec} title={hover || undefined}>
                          {T.savedExcluded(r.spec)}
                        </option>
                      )}
                      {families.map((f) => (
                        <optgroup key={f} label={f}>
                          {shown
                            .filter((o) => o.family === f)
                            .map((o) => (
                              <option key={`${f}|${o.value}`} value={o.value} title={o.label}>
                                {o.value}
                              </option>
                            ))}
                        </optgroup>
                      ))}
                      <option value={CUSTOM}>{T.custom}</option>
                    </select>
                    {isCustom && (
                      <input
                        style={{ ...input, marginTop: space.xs }}
                        value={r.spec}
                        maxLength={200}
                        placeholder={T.customPlaceholder}
                        aria-label={T.aria(n, T.customAria)}
                        onChange={(e) => setRow(i, { spec: e.target.value })}
                      />
                    )}
                    {problems.length > 0 && (
                      <div role="alert" style={{ color: colors.mismatch, marginTop: space.xs }}>
                        {problems.join(" · ")}
                      </div>
                    )}
                  </td>
                  <td style={cell}>
                    <Button small onClick={() => removeRow(i)} aria-label={T.removeAria(n)}>
                      {T.remove}
                    </Button>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      <div style={{ display: "flex", alignItems: "center", gap: space.sm, marginTop: space.sm, flexWrap: "wrap" }}>
        <Button small onClick={addRow} disabled={rows.length >= maxRows}>
          {T.add}
        </Button>
        <span style={{ fontSize: font.sm, color: colors.muted }}>
          {load.state === "loading" && T.loading}
          {load.state === "error" && T.loadError}
          {load.state === "ok" &&
            (shown.length ? T.source(load.source, shown.length) : T.noOptions)}
          {load.state === "ok" && exclude.length > 0 && all.length !== shown.length && ` ${T.excludedNote(all.length - shown.length)}`}
        </span>
      </div>
    </div>
  );
}
