"use client";
// ② 1차 확인 화면(HS 요청 12/01): 서류에서 읽은 값을 서류별로 나란히, 4묶음(선적 기본·제조사·품목·합계·대조), 모두 펼침.
// 줄마다 상태 글자(일치·다름·해결됨·참고·값 없음). '다름'은 묶음 맨 위, 값 아래 [이 값으로]를 누르면 바로 저장.
// 데이터는 GET /history/{row_id}/review 의 sections(백엔드 a1_history/review/panel.py). 담당: KHS
import { useState } from "react";

import { LIST_BLUE, STATE_STYLE, pillDisabled, pillPrimary } from "@/components/review/listUi";
import { colors, font, space } from "@/components/ui/tokens";
import { fmtNumber } from "@/lib/format";
import { PANEL } from "@/lib/text/review";
import type { CellValue, PanelCol, PanelState, PickKey, ReviewItem, ReviewSection } from "@/lib/types/history";

const COLS: PanelCol[] = ["CI", "PL", "BL", "CO", "UNIPASS", "LIST"];
const PICKABLE = new Set<PanelCol>(["CI", "PL", "BL", "UNIPASS"]);

const TONE: Record<PanelState, { fg: string; bg: string }> = {
  일치: { fg: colors.ok, bg: colors.okSoft },
  다름: { fg: colors.mismatch, bg: colors.mismatchSoft },
  해결됨: { fg: STATE_STYLE.manual.color, bg: STATE_STYLE.manual.bg },
  참고: { fg: colors.muted, bg: colors.bgSubtle },
  "값 없음": { fg: colors.muted, bg: colors.bgSubtle },
};

function show(v: CellValue | undefined): string {
  if (v === null || v === undefined || v === "") return "";
  return typeof v === "number" ? fmtNumber(v, 3) : String(v);
}

export function DocSections({
  sections,
  items,
  canPick,
  busy,
  onPick,
  onManual,
}: {
  sections: ReviewSection[];
  items: ReviewItem[];
  canPick: boolean;
  busy: boolean;
  onPick: (item: string, source: PickKey) => void;
  onManual: (item: string, value: string) => void;
}) {
  const [manual, setManual] = useState<Record<string, string>>({});
  const byItem = new Map(items.map((i) => [i.item, i]));
  const used = COLS.filter((c) => sections.some((s) => s.rows.some((r) => show(r.values[c]) !== "")));

  return (
    <div style={{ display: "grid", gap: space.md, marginTop: space.sm }}>
      {sections.map((sec) => (
        <section key={sec.title} aria-label={sec.title}>
          <h4 style={{ margin: `0 0 ${space.xs}px`, fontSize: font.md, color: colors.heading }}>{sec.title}</h4>
          <div style={{ overflowX: "auto" }}>
            <table style={{ width: "100%", borderCollapse: "collapse", fontSize: 13 }}>
              <thead>
                <tr>
                  <th style={{ textAlign: "left", width: 150 }}>{PANEL.item}</th>
                  <th style={{ textAlign: "left", width: 190, background: colors.primarySoft }}>{PANEL.final}</th>
                  <th style={{ textAlign: "left", width: 70 }}>{PANEL.state}</th>
                  {used.map((c) => (
                    <th key={c} style={{ textAlign: "left" }}>
                      {PANEL.cols[c]}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {sec.rows.map((r) => {
                  const tone = TONE[r.status];
                  const it = r.item ? byItem.get(r.item) : undefined;
                  const pick = canPick && (r.status === "다름" || r.status === "해결됨") && Boolean(it);
                  const resolved = r.status === "해결됨" && it?.chosen;
                  return (
                    <tr key={r.label} style={{ verticalAlign: "top", background: r.status === "다름" ? colors.mismatchSoft : undefined }}>
                      <td style={{ fontWeight: 600 }}>{r.label}</td>
                      <td style={{ background: colors.primarySoft }}>
                        <div style={{ fontWeight: 800, color: colors.heading }}>{show(r.final?.value) || "—"}</div>
                        <div style={{ fontSize: 11, color: r.final?.why === "값 없음" ? colors.mismatch : colors.muted }}>{r.final?.why ?? ""}</div>
                      </td>
                      <td>
                        <span style={{ borderRadius: 999, padding: "1px 8px", fontSize: 12, fontWeight: 700, color: tone.fg, background: tone.bg, whiteSpace: "nowrap" }}>
                          {r.status === "다름" ? "■ " : r.status === "일치" ? "✓ " : ""}
                          {r.status}
                        </span>
                        {resolved && <div style={{ fontSize: 11, color: colors.muted, marginTop: 2 }}>{PANEL.chosen(show(it?.chosen?.value))}</div>}
                      </td>
                      {used.map((c) => {
                        const v = show(r.values[c]);
                        return (
                          <td key={c} style={{ textAlign: typeof r.values[c] === "number" ? "right" : "left", fontVariantNumeric: "tabular-nums" }}>
                            {v && pick && PICKABLE.has(c) ? (
                              <button
                                type="button"
                                disabled={busy}
                                title={PANEL.useThis}
                                onClick={() => r.item && onPick(r.item, c as PickKey)}
                                style={{ border: "none", background: "none", padding: 0, font: "inherit", fontWeight: 700, color: colors.text, textDecoration: "underline dotted", cursor: busy ? "wait" : "pointer" }}
                              >
                                {v}
                              </button>
                            ) : v ? (
                              v
                            ) : (
                              <span style={{ color: colors.approved }}>—</span>
                            )}
                            {pick && v && PICKABLE.has(c) && (
                              <button
                                type="button"
                                disabled={busy}
                                onClick={() => r.item && onPick(r.item, c as PickKey)}
                                style={{ display: "block", marginTop: 4, padding: "4px 10px", borderRadius: 10, border: `2px solid ${LIST_BLUE}`, background: "#fff", color: LIST_BLUE, fontWeight: 800, fontSize: 12, cursor: busy ? "wait" : "pointer" }}
                              >
                                {PANEL.useThis}
                              </button>
                            )}
                            {pick && c === "LIST" && r.item && (
                              <span style={{ display: "flex", gap: 4, marginTop: 4 }}>
                                <input
                                  aria-label={`${r.label} ${PANEL.manual}`}
                                  placeholder={PANEL.manual}
                                  value={manual[r.item] ?? ""}
                                  onChange={(e) => setManual({ ...manual, [r.item as string]: e.target.value })}
                                  style={{ width: 110, padding: "2px 6px", fontSize: 12 }}
                                />
                                <button
                                  type="button"
                                  disabled={busy || !(manual[r.item] ?? "").trim()}
                                  onClick={() => r.item && onManual(r.item, manual[r.item] ?? "")}
                                  style={{ ...pillPrimary, height: 26, fontSize: 12, ...(busy ? pillDisabled : {}) }}
                                >
                                  {PANEL.save}
                                </button>
                              </span>
                            )}
                          </td>
                        );
                      })}
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </section>
      ))}
    </div>
  );
}
