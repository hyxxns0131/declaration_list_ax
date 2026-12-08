"use client";
// 규칙 설정·화주관리 팝업 맨 위 '화주 메모·특이사항'(서술형 메모, 12/07). 담당: JUJ
// 화주마다 따로 저장되는 참고용 메모(설정 키 shipper_notes 하나만 쓴다)다. 규칙이 아니라서 실적·판단 로직은 읽지 않고,
// 메모만 고쳐 저장하면 새 규칙 버전·새 규칙 기간이 생기지 않는다. 저장은 다른 설정과 같은 [저장] 버튼으로 한다.
// 보기: 저장된 글을 줄바꿈·빈 줄 그대로(pre-wrap) 보여 주고 [메모 수정]. 수정: 여러 줄 큰 입력칸.
// 화주가 바뀌면 부모가 key를 바꿔 새로 그린다(보기 상태로 시작).
import { useState } from "react";

import { Button } from "@/components/ui/Button";
import { colors, font, radius, space } from "@/components/ui/tokens";
import { SETTINGS } from "@/lib/text/settings";

const T = SETTINGS.notes;

export function ShipperNotes({ value, onChange }: { value: string; onChange: (text: string) => void }) {
  const [editing, setEditing] = useState(false);
  const empty = value.trim() === "";

  return (
    <section
      aria-label={T.title}
      style={{
        background: colors.bg,
        border: `1px solid ${colors.border}`,
        borderRadius: radius,
        padding: `${space.md}px ${space.md + 2}px`,
        marginBottom: space.md,
      }}
    >
      <div style={{ display: "flex", alignItems: "center", gap: space.sm, paddingBottom: space.sm }}>
        <h3 style={{ margin: 0, fontSize: font.lg, fontWeight: 700, color: colors.text }}>
          {editing ? <label htmlFor="shipper-notes">{T.title}</label> : T.title}
        </h3>
        <span style={{ fontSize: font.sm, color: colors.muted }}>{T.reference}</span>
        <div style={{ marginLeft: "auto" }}>
          <Button small onClick={() => setEditing((e) => !e)} aria-expanded={editing}>
            {editing ? T.done : T.edit}
          </Button>
        </div>
      </div>

      {editing ? (
        <>
          <textarea
            id="shipper-notes"
            value={value}
            onChange={(e) => onChange(e.target.value)}
            maxLength={T.max}
            rows={14}
            placeholder={T.placeholder}
            style={{
              width: "100%",
              minHeight: 280,
              boxSizing: "border-box",
              font: "inherit",
              fontSize: font.md,
              lineHeight: 1.7,
              padding: space.sm + 2,
              border: `1px solid ${colors.border}`,
              borderRadius: radius,
              resize: "vertical",
              whiteSpace: "pre-wrap",
            }}
          />
          <div style={{ display: "flex", gap: space.sm, fontSize: font.sm, color: colors.muted, marginTop: space.xs }}>
            <span>{T.hint}</span>
            <span style={{ marginLeft: "auto", whiteSpace: "nowrap" }}>{T.count(value.length)}</span>
          </div>
        </>
      ) : (
        <div
          data-testid="shipper-notes-view"
          style={{
            whiteSpace: "pre-wrap", // 줄바꿈·빈 줄을 입력한 그대로
            overflowWrap: "anywhere",
            fontSize: font.md,
            lineHeight: 1.7,
            color: empty ? colors.muted : colors.text,
            background: colors.bgSubtle,
            borderRadius: radius,
            padding: `${space.sm}px ${space.sm + 2}px`,
            minHeight: 48,
          }}
        >
          {empty ? T.empty : value}
        </div>
      )}
    </section>
  );
}
