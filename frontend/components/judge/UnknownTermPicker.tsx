"use client";
// 라벨에서 못 맞춘 재질 표기 하나: 전에 고른 값(기억) → [AI 후보](누를 때만) → 후보를 고르고 [저장하기]를 눌러야 기억(12/01: 누르기만 해도 저장되던 것 바꿈).
// 재질 칸은 바꾸지 않는다(확정은 [근거]·탭 5에서 담당자). 12/01 LSY 결정: 학습 아님, 기억·추천만. 담당: LSY
import { useEffect, useState } from "react";

import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { colors, font } from "@/components/ui/tokens";
import { forgetLabelTerm, rememberLabelTerm, suggestLabelTerm } from "@/lib/api/judge";
import type { TermSuggest } from "@/lib/api/judge";
import { JUDGE } from "@/lib/text/judge";

const A = JUDGE.aiTerm;

export function UnknownTermPicker({ shipperId, term }: { shipperId: string; term: string }) {
  const [data, setData] = useState<TermSuggest | null>(null);
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState("");
  const [chosen, setChosen] = useState("");

  useEffect(() => {
    if (!shipperId) return;
    suggestLabelTerm(shipperId, term).then(setData).catch(() => setData(null));
  }, [shipperId, term]);

  const askAi = async () => {
    setBusy(true);
    setNote("");
    try {
      setData(await suggestLabelTerm(shipperId, term, true));
    } catch {
      setNote(A.fail);
    } finally {
      setBusy(false);
    }
  };
  const save = async () => {
    if (!chosen) return;
    await rememberLabelTerm(shipperId, term, chosen);
    setData((d) => (d ? { ...d, remembered: chosen } : d));
    setNote(A.remembered(chosen));
    setChosen("");
  };
  const forget = async () => {
    await forgetLabelTerm(shipperId, term);
    setData((d) => (d ? { ...d, remembered: "", candidates: d.candidates.filter((c) => c.how !== "전에 고른 값") } : d));
    setNote(A.forgot);
  };

  const cands = data?.candidates ?? [];
  return (
    <div style={{ display: "grid", gap: 4, fontSize: font.sm }}>
      <div style={{ display: "flex", flexWrap: "wrap", gap: 4, alignItems: "center" }}>
        <Badge tone="needCheck">? {A.unknown}</Badge>
        {cands.map((c) => (
          <button
            key={c.code_name}
            type="button"
            onClick={() => setChosen(chosen === c.code_name ? "" : c.code_name)}
            title={[c.how, c.reason, A.pickHint].filter(Boolean).join(" · ")}
            style={{
              border: `${chosen === c.code_name ? 2 : 1}px solid ${chosen === c.code_name || data?.remembered === c.code_name ? colors.primary : colors.border}`,
              borderRadius: 999,
              background: chosen === c.code_name ? colors.primarySoft : colors.bg,
              padding: "0 8px",
              cursor: "pointer",
              font: "inherit",
            }}
          >
            {c.code_name} <span style={{ color: colors.muted }}>({c.how})</span>
          </button>
        ))}
        <Button small variant="ghost" onClick={() => void askAi()} disabled={busy}>
          {busy ? A.asking : A.ask}
        </Button>
        {chosen && chosen !== data?.remembered && (
          <Button small variant="primary" onClick={() => void save()}>
            {A.save}
          </Button>
        )}
        {data?.remembered && !chosen && (
          <span style={{ display: "inline-flex", gap: 4, alignItems: "center", color: colors.ok }}>
            {A.saved}
            <button
              type="button"
              onClick={() => void forget()}
              style={{ background: "none", border: "none", padding: 0, cursor: "pointer", color: colors.muted, font: "inherit", textDecoration: "underline" }}
            >
              {A.forget}
            </button>
          </span>
        )}
      </div>
      {(note || data?.note) && <div style={{ color: colors.muted }}>{note || data?.note}</div>}
    </div>
  );
}
