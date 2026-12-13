"use client";
// 비고 칸: ⚠️ 하나에 한 줄, 누르면 전체 글자 펼침/접기(12/04 LSY). 판단 수정(탭 4 신고건 표)용 —
// 검역이력 표(FinalEditTable)는 엑셀처럼 한 줄, 마우스를 올리면 전체. 담당: LSY
import { useState } from "react";

import { colors, font } from "@/components/ui/tokens";
import { JUDGE } from "@/lib/text/judge";

const F = JUDGE.finalEdit;
const MAX_LINES = 3; // 접었을 때 무조건 3줄 안(12/04 LSY): 다 보이면 그대로, 가려지는 게 있으면 2줄 + '더 보기' 줄
const LONG = 38; // 이보다 긴 줄은 칸에서 잘려 보일 수 있어 '더 보기'를 붙인다(어림)

export function NoteCell({ text }: { text: string }) {
  const [open, setOpen] = useState(false);
  const parts = text.split(/\n|(?=⚠)/).map((t) => t.trim()).filter(Boolean);
  const cut = parts.length > MAX_LINES || parts.some((t) => t.length > LONG);
  const keep = cut ? Math.min(parts.length, MAX_LINES - 1) : parts.length;
  return (
    <span
      role="button"
      tabIndex={-1}
      title={open ? F.noteClose : F.noteOpen}
      onClick={() => setOpen((o) => !o)}
      style={{ display: "block", cursor: "pointer", whiteSpace: open ? "normal" : "nowrap", maxWidth: "100%" }}
    >
      {(open ? parts : parts.slice(0, keep)).map((t, i) => (
        <span key={i} style={{ display: "block", overflow: "hidden", textOverflow: "ellipsis" }}>
          {t}
        </span>
      ))}
      {!open && cut && (
        <span style={{ display: "block", color: colors.primary, fontSize: font.sm, fontWeight: 600 }}>
          {parts.length > keep ? F.noteMore(parts.length - keep) : F.noteOpen}
        </span>
      )}
    </span>
  );
}
