"use client";
// 규칙 설정·화주설정 팝업 맨 위 '화주 메모·특이사항'(서술형 메모, 12/07). 담당: JUJ
// card(화면 배치 스위치 color_skip_on_top, A사 12/08)면 '화주 특이사항' 카드: ① 화주 특징(이 메모) + ② 색상 비교(children 체크박스).
// 그 밖의 화주(B사·새 화주)는 기존 메모 칸 그대로.
// 화주마다 따로 저장되는 참고용 메모(설정 키 shipper_notes 하나만 쓴다)다. 규칙이 아니라서 실적·판단 로직은 읽지 않고,
// 메모만 고쳐 저장하면 새 규칙 버전·새 규칙 기간이 생기지 않는다. 저장은 다른 설정과 같은 [저장] 버튼으로 한다.
// 보기: 저장된 글을 줄바꿈·빈 줄 그대로(pre-wrap) 보여 주고 [메모 수정]. 수정: 여러 줄 큰 입력칸.
// 화주가 바뀌면 부모가 key를 바꿔 새로 그린다(보기 상태로 시작).
import { useState, type ReactNode } from "react";

import { Button } from "@/components/ui/Button";
import { colors, font, radius, space } from "@/components/ui/tokens";
import { SETTINGS } from "@/lib/text/settings";

const T = SETTINGS.notes;

export function ShipperNotes({
  value,
  onChange,
  card = false,
  children,
}: {
  value: string;
  onChange: (text: string) => void;
  /** '화주 특이사항' 카드 모양(① 화주 특징 + children) */
  card?: boolean;
  /** 메모 아래 별도 항목(② 색상 비교) */
  children?: ReactNode;
}) {
  const [editing, setEditing] = useState(false);
  const empty = value.trim() === "";
  const memoLabel = card ? T.memoTitle : T.title;
  const header = (
    <>
      {editing ? <label htmlFor="shipper-notes">{memoLabel}</label> : memoLabel}
    </>
  );

  return (
    <section
      aria-label={card ? T.cardTitle : T.title}
      style={{
        background: colors.bg,
        border: `1px solid ${colors.border}`,
        borderRadius: radius,
        padding: `${space.md}px ${space.md + 2}px`,
        marginBottom: space.md,
      }}
    >
      {card && (
        <h3 style={{ margin: 0, paddingBottom: space.sm + 4, fontSize: font.lg, fontWeight: 700, color: colors.text }}>
          {T.cardTitle}
        </h3>
      )}
      <div style={{ display: "flex", alignItems: "center", gap: space.sm, paddingBottom: space.sm }}>
        {card ? (
          <h4 style={{ margin: 0, fontSize: font.md, fontWeight: 700, color: colors.text }}>{header}</h4>
        ) : (
          <h3 style={{ margin: 0, fontSize: font.lg, fontWeight: 700, color: colors.text }}>{header}</h3>
        )}
        <span style={{ fontSize: font.sm, color: colors.muted }}>{card ? T.cardReference : T.reference}</span>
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
            placeholder={card ? T.cardPlaceholder : T.placeholder}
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
          {empty ? (card ? T.cardEmpty : T.empty) : value}
        </div>
      )}
      {children}
    </section>
  );
}
