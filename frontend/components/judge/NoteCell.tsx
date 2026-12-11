"use client";
// 비고 칸: 한 줄로(12/11), 누르면 전체 글자 펼침/접기(12/04 LSY). 판단 수정(탭 4 신고건 표)용 —
// 검역이력 표(FinalEditTable)는 엑셀처럼 한 줄, 마우스를 올리면 전체. 담당: LSY
import { useState } from "react";

import { JUDGE } from "@/lib/text/judge";

const F = JUDGE.finalEdit;
// 접었을 때 한 줄(12/11 LSY: 행 높이 통일, 구글 시트처럼). 마우스를 올리면 전체, 누르면 펼침/접기

export function NoteCell({ text }: { text: string }) {
  const [open, setOpen] = useState(false);
  const parts = text.split(/\n|(?=⚠)/).map((t) => t.trim()).filter(Boolean);
  const oneLine = parts.join(" ");
  return (
    <span
      role="button"
      tabIndex={-1}
      title={open ? F.noteClose : oneLine}
      onClick={() => setOpen((o) => !o)}
      style={{
        display: "block",
        cursor: "pointer",
        maxWidth: "100%",
        overflow: "hidden",
        textOverflow: "ellipsis",
        whiteSpace: open ? "normal" : "nowrap",
      }}
    >
      {open
        ? parts.map((t, i) => (
            <span key={i} style={{ display: "block" }}>
              {t}
            </span>
          ))
        : oneLine}
    </span>
  );
}
