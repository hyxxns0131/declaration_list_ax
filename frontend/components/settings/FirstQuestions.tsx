"use client";
// 새 화주 필수 질문 카드(HS 12/12, 설계 docs/notes/KHS/first_questions_logic_1212.md). 담당: KHS
// 첫 선적서류를 AI가 먼저 읽어 규칙 칸을 채운 뒤(초록), 꼭 필요한데 서류로 알 수 없는 것만 여기서 묻는다.
// 답하면 그 규칙 값을 바꾼다(편집 상태 = 파랑, 직접 고른 값). 실제 저장은 화면 위 [저장] → 저장 확인 팝업.
// 질문 문구·선택지는 backend/rules/first_questions.json 한 곳에서 온다.
import { useState } from "react";

import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { colors, font, radius, space } from "@/components/ui/tokens";
import type { FirstQuestion, FirstQuestionChoice } from "@/lib/api/settings";
import { SETTINGS } from "@/lib/text/settings";
import type { RuleValue } from "@/lib/types/settings";

const F = SETTINGS.first;

function show(v: RuleValue): string {
  if (Array.isArray(v)) return v.map(String).join(", ");
  if (typeof v === "boolean") return v ? F.yes : F.no;
  return v === null ? SETTINGS.confirm.empty : String(v);
}

/** AI 추측 값 → 그 값을 가진 선택지 이름(없으면 값 그대로) */
function guessLabel(q: FirstQuestion): string {
  const g = q.guess;
  if (!g) return "";
  const hit = q.choices.find((c) => q.keys.some((k) => k in c.values && JSON.stringify(c.values[k]) === JSON.stringify(g.value)));
  return hit ? hit.label : show(g.value);
}

export function FirstQuestions({
  questions,
  hidden,
  onAnswer,
}: {
  /** 아직 답하지 않은 질문만(답한 키는 부르는 쪽이 뺀다) */
  questions: FirstQuestion[];
  hidden: { id: string; text: string; why: string }[];
  onAnswer: (values: Record<string, RuleValue>) => void;
}) {
  const [inputFor, setInputFor] = useState<{ id: string; choice: FirstQuestionChoice } | null>(null);
  const [num, setNum] = useState("");
  if (questions.length === 0 && hidden.length === 0) return null;

  const pick = (q: FirstQuestion, c: FirstQuestionChoice) => {
    if (c.input) {
      setInputFor({ id: q.id, choice: c });
      setNum(String(c.input.default ?? ""));
      return;
    }
    setInputFor(null);
    onAnswer(c.values);
  };

  return (
    <section
      aria-label={F.qTitle}
      style={{
        border: `1px solid ${colors.border}`,
        borderRadius: radius,
        padding: space.md,
        marginBottom: space.md,
        background: colors.surface,
      }}
    >
      {questions.length > 0 && (
        <>
          <h3 style={{ margin: 0, fontSize: font.lg, fontWeight: 700, color: colors.text }}>
            {F.qTitle} <Badge tone="mismatch">{questions.length}</Badge>
          </h3>
          <div style={{ fontSize: font.sm, color: colors.muted, margin: `${space.xs}px 0 ${space.sm}px` }}>{F.qSub}</div>
          <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(260px, 1fr))", gap: space.sm }}>
            {questions.map((q) => (
              <div
                key={q.id}
                data-testid={`first-q-${q.id}`}
                style={{
                  border: `1px solid ${colors.mismatch}`,
                  borderRadius: radius,
                  padding: space.sm + 2,
                  background: colors.bg,
                }}
              >
                <div style={{ display: "flex", gap: space.xs, alignItems: "flex-start" }}>
                  <Badge tone="mismatch">{F.qNeed}</Badge>
                  <strong style={{ fontSize: font.md }}>{q.text}</strong>
                </div>
                {q.why && <div style={{ fontSize: font.sm, color: colors.muted, marginTop: space.xs }}>{q.why}</div>}
                {q.guess && (
                  <div style={{ fontSize: font.sm, color: colors.ok, marginTop: space.xs }}>
                    {F.qGuess}: {guessLabel(q)} — {q.guess.evidence}
                  </div>
                )}
                <div style={{ display: "flex", gap: space.xs, flexWrap: "wrap", marginTop: space.sm }}>
                  {q.choices.map((c) => (
                    <Button key={c.label} small onClick={() => pick(q, c)}>
                      {c.label}
                    </Button>
                  ))}
                </div>
                {inputFor?.id === q.id && inputFor.choice.input && (
                  <div style={{ display: "flex", gap: space.xs, alignItems: "center", marginTop: space.sm }}>
                    <label style={{ fontSize: font.sm }}>
                      {inputFor.choice.input.label}{" "}
                      <input
                        type="number"
                        min={1}
                        value={num}
                        onChange={(e) => setNum(e.target.value)}
                        style={{ width: 70, padding: 2 }}
                      />
                    </label>
                    <Button
                      small
                      variant="primary"
                      disabled={!(Number(num) > 0)}
                      onClick={() => {
                        const inp = inputFor.choice.input;
                        if (!inp) return;
                        onAnswer({ ...inputFor.choice.values, [inp.key]: Math.floor(Number(num)) });
                        setInputFor(null);
                      }}
                    >
                      {F.qApply}
                    </Button>
                  </div>
                )}
              </div>
            ))}
          </div>
        </>
      )}
      {hidden.length > 0 && (
        <details style={{ marginTop: questions.length > 0 ? space.sm : 0, fontSize: font.sm, color: colors.muted }}>
          <summary>{F.hiddenTitle(hidden.length)}</summary>
          <ul style={{ margin: `${space.xs}px 0 0`, paddingLeft: 18 }}>
            {hidden.map((h) => (
              <li key={h.id}>
                {h.text} — {h.why}
              </li>
            ))}
          </ul>
        </details>
      )}
    </section>
  );
}
