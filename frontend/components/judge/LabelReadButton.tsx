"use client";
// 재질 칸 옆 작은 [라벨] 버튼 — 누르면 그 행의 라벨 읽기 창(LabelReadBox)이 뜬다. 담당: LSY (12/03)
// PM 계획(12/03): '검역 신고 작성' ② 검토 표의 재질 칸 옆에 끼운다. 어떤 모델의 라벨인지 창 제목에 보인다.
// 라벨 읽기는 재질 판단 참고용 — 재질 칸은 담당자가 [재질 칸을 라벨 값으로 바꾸기]를 누를 때만 바뀐다(AGENTS 7-9).
import { useState } from "react";
import { createPortal } from "react-dom";

import { LabelReadBox } from "@/components/judge/LabelReadBox";
import { Modal } from "@/components/ui/Modal";
import { colors, font } from "@/components/ui/tokens";
import { JUDGE } from "@/lib/text/judge";

const L = JUDGE.detail.label;

export function LabelReadButton({
  rowId,
  model,
  shipperId,
  onChanged,
}: {
  rowId: string;
  model: string;
  shipperId: string;
  /** 재질 칸을 라벨 값으로 바꾸는 등 행이 바뀌면 부름 → 표 다시 불러오기 */
  onChanged?: () => void;
}) {
  const [open, setOpen] = useState(false);
  return (
    <>
      <button
        type="button"
        onClick={(e) => {
          e.stopPropagation();
          setOpen(true);
        }}
        onMouseDown={(e) => e.stopPropagation()}
        title={L.buttonHint}
        aria-label={`${L.title}${model ? ` (${model})` : ""}`}
        style={{
          border: `1px solid ${colors.border}`,
          background: colors.bg,
          color: colors.primary,
          borderRadius: 4,
          fontSize: font.sm,
          lineHeight: 1.2,
          padding: "0 5px",
          cursor: "pointer",
          whiteSpace: "nowrap",
        }}
      >
        {L.button}
      </button>
      {open &&
        createPortal(
          <Modal title={L.modalTitle(model)} onClose={() => setOpen(false)} width={720}>
            <LabelReadBox rowId={rowId} model={model} shipperId={shipperId} onChanged={onChanged} autoRead showTitle={false} />
          </Modal>,
          document.body,
        )}
    </>
  );
}
