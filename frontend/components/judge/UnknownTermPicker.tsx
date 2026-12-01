"use client";
// 라벨에서 못 맞춘 재질 표기 하나: 전에 고른 값(기억) → [AI 후보](누를 때만) → 고르면 기억(다음부터 '전에 고른 값' 후보로).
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
  const pick = async (code: string) => {
    await rememberLabelTerm(shipperId, term, code);
    setData((d) => (d ? { ...d, remembered: code } : d));
    setNote(A.remembered(code));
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
            onClick={() => void pick(c.code_name)}
            title={[c.how, c.reason, A.pickHint].filter(Boolean).join(" · ")}
            style={{
              border: `1px solid ${data?.remembered === c.code_name ? colors.primary : colors.border}`,
              borderRadius: 999,
              background: data?.remembered === c.code_name ? colors.primarySoft : colors.bg,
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
        {data?.remembered && (
          <Button small variant="ghost" onClick={() => void forget()}>
            {A.forget}
          </Button>
        )}
      </div>
      {(note || data?.note) && <div style={{ color: colors.muted }}>{note || data?.note}</div>}
    </div>
  );
}
