"use client";
// 비고 칸: ⚠️ 하나에 한 줄, 누르면 전체 글자 펼침/접기(12/04 LSY). 판단 수정(탭 4 신고건 표)용 —
// 검역이력 표(FinalEditTable)는 엑셀처럼 한 줄, 마우스를 올리면 전체. 담당: LSY
import { useState } from "react";

import { JUDGE } from "@/lib/text/judge";

const F = JUDGE.finalEdit;

export function NoteCell({ text }: { text: string }) {
  const [open, setOpen] = useState(false);
  const parts = text.split(/(?=⚠)/).map((t) => t.trim()).filter(Boolean);
  return (
    <span
      role="button"
      tabIndex={-1}
      title={open ? F.noteClose : F.noteOpen}
      onClick={() => setOpen((o) => !o)}
      style={{ display: "block", cursor: "pointer", whiteSpace: open ? "normal" : "nowrap", maxWidth: "100%" }}
    >
      {parts.map((t, i) => (
        <span key={i} style={{ display: "block", overflow: "hidden", textOverflow: "ellipsis" }}>
          {t}
        </span>
      ))}
    </span>
  );
}
