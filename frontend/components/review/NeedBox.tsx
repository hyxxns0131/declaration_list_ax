"use client";
// 검수 패널 맨 위 "필요한 것"(HS 요청 12/01): 이 행에 남은 일을 하나도 빼지 않고(③ 상태와 같은 근거) 칸 이름 + 이유 + 할 일로.
// 근거: 칸 flag(입력 필요·확인 필요·불일치) → rowIssues, 비고의 ⚠️ 줄, 새 모델이면 드라이브 모델 폴더 자료. 글자로(색만 아님). 담당: KHS
import { rowIssues } from "@/components/review/rowIssues";
import { colors, font, space } from "@/components/ui/tokens";
import { NEED } from "@/lib/text/review";
import type { HistoryRow } from "@/lib/types/history";

const NOTE = "비고";
const MATERIAL = "재질 (재질 코드명으로 작성, 가나다 순으로 기재)";

export function NeedBox({ row, modelDocs }: { row: HistoryRow; modelDocs?: { path: string; files: string[] } | null }) {
  if (row.status === "승인") return null;
  const issues = rowIssues(row);
  const names = new Set(issues.map((i) => i.column.split(" (")[0]));
  const note = String(row.cells[NOTE]?.final_value ?? row.cells[NOTE]?.ai_value ?? "");
  // 비고의 ⚠️ 줄 중 위 칸 목록과 겹치지 않는 것(참고는 할 일이 아니므로 뺀다)
  const extra = note
    .split("\n")
    .map((l) => l.replace(/^⚠️\s*/, "").trim())
    // 참고(고를 것 아님)는 뺀다: '참고: …', '반입 수량: …'(유니패스 반입 수량 ↔ B/L은 아래 표에 참고로 보임, 12/01)
    .filter((l) => l && !l.startsWith("참고") && !l.startsWith("반입 수량"))
    .filter((l) => {
      const label = l.split(":")[0].trim();
      return !names.has(label) && !(label === "실적" && names.has("실적접수번호")) && !(label === "등록 정보" && names.has("재질"));
    });
  const lines = [
    ...issues.map((i) => {
      const col = i.column.split(" (")[0];
      const hint =
        i.column === MATERIAL && modelDocs && modelDocs.files.length > 0 ? ` ${NEED.driveHint(modelDocs.path, modelDocs.files)}` : "";
      return `${col}: ${i.text}${hint}`;
    }),
    ...extra,
  ];
  if (!lines.length) return null;
  return (
    <div
      role="alert"
      style={{ margin: `${space.sm}px 0`, padding: `${space.sm}px ${space.md}px`, border: `2px solid ${colors.mismatch}`, borderRadius: 12, background: colors.mismatchSoft }}
    >
      <strong style={{ color: colors.mismatch, fontSize: font.md }}>
        ■ {NEED.title} ({lines.length})
      </strong>
      <ol style={{ margin: `${space.xs}px 0 0`, paddingLeft: 22, color: colors.mismatch, fontSize: font.sm, lineHeight: 1.6 }}>
        {lines.map((l) => (
          <li key={l}>{l}</li>
        ))}
      </ol>
    </div>
  );
}
