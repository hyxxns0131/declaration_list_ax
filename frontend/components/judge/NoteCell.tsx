"use client";
// 비고 칸: ⚠️ 하나에 한 줄, 누르면 전체 글자 펼침/접기(12/04 LSY). 판단 수정(탭 4 신고건 표)용 —
// 검역이력 표(FinalEditTable)는 엑셀처럼 한 줄, 마우스를 올리면 전체. 담당: LSY
import { useState } from "react";

import { colors, font } from "@/components/ui/tokens";
import { JUDGE } from "@/lib/text/judge";

const F = JUDGE.finalEdit;
const MAX_LINES = 3; // 접었을 때 모두 3줄 안: ⚠️ 3개까지는 그대로, 넘으면 2줄 + '+N개 더 보기'(12/04 LSY)

export function NoteCell({ text }: { text: string }) {
  const [open, setOpen] = useState(false);
  const parts = text.split(/(?=⚠)/).map((t) => t.trim()).filter(Boolean);
  const keep = parts.length > MAX_LINES ? MAX_LINES - 1 : parts.length;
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
      {!open && parts.length > keep && (
        <span style={{ display: "block", color: colors.primary, fontSize: font.sm }}>{F.noteMore(parts.length - keep)}</span>
      )}
    </span>
  );
}
