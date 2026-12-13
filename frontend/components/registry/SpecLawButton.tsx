"use client";
// 재질 구분 기준(법령) 보기 — 가. 유리제 · 나. 도자기제·옹기류 · 다. 법랑(12/07 추가) — 실적 관리 작은 버튼 → 팝업(HS 요청 12/07). 담당: KHS
// 값은 HS가 준 표(기구 및 용기·포장의 기준 및 규격, 식약처 고시 제2026-72호 기준)를 그대로 옮긴 참고용이다.
// 판단에 쓰지 않는다(판단 수치는 rules/default.json). 고시가 바뀌면 lib/text/registry.ts의 specLaw만 고친다. 최신본 확인 필요.
import { useState } from "react";
import { createPortal } from "react-dom";

import { PillButton } from "@/components/ui/PillButton";
import { Modal } from "@/components/ui/Modal";
import { colors, font, space } from "@/components/ui/tokens";
import { REGISTRY } from "@/lib/text/registry";

const L = REGISTRY.specLaw;
const cell = { border: "1px solid #444", padding: "4px 8px", fontSize: font.sm, verticalAlign: "middle" } as const;
const head = { ...cell, background: "#cccccc", fontWeight: 700, textAlign: "center" } as const;

function SpecTable({ t }: { t: (typeof L.tables)[number] }) {
  const extra = t.extra; // 비소 칸(도자기제·옹기류만)
  return (
    <section style={{ marginBottom: space.lg }}>
      <h3 style={{ margin: `0 0 ${space.xs}px`, fontSize: font.md }}>📐 {t.title}</h3>
      <table style={{ borderCollapse: "collapse", width: "100%" }}>
        <thead>
          <tr>
            <th style={head} colSpan={3}>
              {L.cols.kind}
            </th>
            <th style={head}>{L.cols.lead}</th>
            <th style={head}>{L.cols.cadmium}</th>
            {extra && <th style={head}>{extra.label}</th>}
          </tr>
        </thead>
        <tbody>
          <tr>
            <td style={cell} rowSpan={4}>
              {L.deep}
            </td>
            <td style={cell} colSpan={2}>
              {L.heating}
            </td>
            <td style={cell}>{t.heating[0]}</td>
            <td style={cell}>{t.heating[1]}</td>
            {extra && (
              <td style={cell} rowSpan={4}>
                {extra.deep}
              </td>
            )}
          </tr>
          {t.volumes.map((v, i) => (
            <tr key={v[0]}>
              {i === 0 && (
                <td style={cell} rowSpan={t.volumes.length}>
                  {L.other}
                </td>
              )}
              <td style={cell}>{v[0]}</td>
              <td style={cell}>{v[1]}</td>
              <td style={cell}>{v[2]}</td>
            </tr>
          ))}
          <tr>
            <td style={cell} colSpan={3}>
              {L.shallow}
            </td>
            <td style={cell}>{t.shallow[0]}</td>
            <td style={cell}>{t.shallow[1]}</td>
            {extra && <td style={cell}>{extra.shallow}</td>}
          </tr>
        </tbody>
      </table>
    </section>
  );
}

/** 다. 법랑: 깊은 것(가열조리용·이외 × 용량 3 L) + 얕은 것(가열조리용·이외), 납·카드뮴·안티몬 */
function EnamelTable() {
  const E = L.enamel;
  const labelOf = (u: string) => (u === "heating" ? L.heating : E.otherUse);
  const deepRows = E.deep.reduce((n, d) => n + d.volumes.length, 0);
  return (
    <section style={{ marginBottom: space.lg }}>
      <h3 style={{ margin: `0 0 ${space.xs}px`, fontSize: font.md }}>📐 {E.title}</h3>
      <table style={{ borderCollapse: "collapse", width: "100%" }}>
        <thead>
          <tr>
            <th style={head} colSpan={3}>
              {L.cols.kind}
            </th>
            <th style={head}>{L.cols.lead}</th>
            <th style={head}>{L.cols.cadmium}</th>
            <th style={head}>{E.antimony}</th>
          </tr>
        </thead>
        <tbody>
          {E.deep.flatMap((d, di) =>
            d.volumes.map((v, vi) => (
              <tr key={`${d.use}-${v[0]}`}>
                {di === 0 && vi === 0 && (
                  <td style={cell} rowSpan={deepRows}>
                    {L.deep}
                  </td>
                )}
                {vi === 0 && (
                  <td style={cell} rowSpan={d.volumes.length}>
                    {labelOf(d.use)}
                  </td>
                )}
                {v.map((x, i) => (
                  <td key={i} style={cell}>
                    {x}
                  </td>
                ))}
              </tr>
            )),
          )}
          {E.shallow.map((s, si) => (
            <tr key={`shallow-${s.use}`}>
              {si === 0 && (
                <td style={cell} rowSpan={E.shallow.length}>
                  {L.shallow}
                </td>
              )}
              <td style={cell} colSpan={2}>
                {labelOf(s.use)}
              </td>
              {s.values.map((x, i) => (
                <td key={i} style={cell}>
                  {x}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  );
}

export function SpecLawButton() {
  const [open, setOpen] = useState(false);
  return (
    <>
      <PillButton icon="arrow" onClick={() => setOpen(true)} aria-haspopup="dialog" title={L.hint}>
        {L.button}
      </PillButton>
      {open &&
        createPortal(
          <Modal title={L.title} onClose={() => setOpen(false)} width={860}>
            {L.tables.map((t) => (
              <SpecTable key={t.title} t={t} />
            ))}
            <EnamelTable />
            <p style={{ margin: 0, fontSize: font.sm, color: colors.muted }}>{L.note}</p>
          </Modal>,
          document.body,
        )}
    </>
  );
}
