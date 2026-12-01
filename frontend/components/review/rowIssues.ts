// ③ 행 상태를 처음 보는 사람도 알 수 있게: "무엇이 문제 — 무엇을 하면 됨" 한 문장씩(HS 요청 11/30). 담당: KHS
// 칸의 flag·memo·근거(백엔드가 남긴 이유)를 보고 정한다. 문구는 lib/text/home.ts ISSUES 한 곳.
import { ISSUES } from "@/lib/text/home";
import type { Field, HistoryRow } from "@/lib/types/history";

export type IssueAction = "edit" | "review" | "registry" | "factories" | "upload" | "none";
export interface RowIssue {
  column: string;
  text: string; // 한 문장(무엇이 문제 — 무엇을 하면 됨)
  short: string; // 상태 칸에 보일 짧은 말
  action: IssueAction;
}

const MATERIAL = "재질 (재질 코드명으로 작성, 가나다 순으로 기재)";
const RECORD = "실적접수번호 (승인일)";

function open(f: Field): boolean {
  return f.final_value === null || f.final_value === undefined;
}

function one(col: string, f: Field): RowIssue | null {
  const memo = `${f.memo ?? ""} ${String(f.ai_value ?? "")}`;
  const name = col.split(" (")[0];
  if (f.flag === "mismatch") return { column: col, ...ISSUES.mismatch(name), action: "review" };
  if (col === MATERIAL) {
    if (memo.includes("모델 확정")) return { column: col, ...ISSUES.materialWaitModel, action: "review" };
    if (memo.includes("자료 추가 필요") || f.evidence.some((e) => e.note.includes("근거 없음")))
      return { column: col, ...ISSUES.materialNotRegistered, action: "registry" };
  }
  if (col === "제조사") {
    if (memo.includes("C/O 자료 추가 필요")) return { column: col, ...ISSUES.makerNoCo, action: "upload" };
    if (memo.includes("등록된 해외제조업소가 없음")) return { column: col, ...ISSUES.makerNotFound, action: "factories" };
    if (memo.includes("C/O 없음")) return { column: col, ...ISSUES.makerFromPast, action: "edit" };
    if (memo.includes("주소")) return { column: col, ...ISSUES.makerAddress, action: "factories" };
  }
  if (col === RECORD) {
    if (memo.includes("재질이 정해지지")) return { column: col, ...ISSUES.recordWaitMaterial, action: "none" };
    if (memo.includes("모델 확정") || memo.includes("제조사 확정")) return { column: col, ...ISSUES.recordWaitMaterial, action: "none" };
    if (memo.includes("정밀검사 대상")) return { column: col, ...ISSUES.recordPrecise, action: "none" };
    if (memo.includes("등록된 실적") || memo.includes("이력 없음")) return { column: col, ...ISSUES.recordNone, action: "registry" };
    if (memo.includes("포함하지")) return { column: col, ...ISSUES.recordNotCover, action: "registry" };
  }
  if (f.flag === "need_input") return { column: col, ...ISSUES.emptyCell(name), action: "edit" };
  if (f.flag === "need_check") return { column: col, ...ISSUES.checkCell(name, (f.memo ?? "").replace(/^확인 필요:\s*/, "")), action: "edit" };
  return null;
}

/** 이 행에서 사람이 볼 것(입력 필요 먼저). 사람이 이미 넣은 칸은 뺀다 */
export function rowIssues(r: HistoryRow): RowIssue[] {
  const out: RowIssue[] = [];
  for (const [col, f] of Object.entries(r.cells)) {
    if (!open(f) || !["need_input", "need_check", "mismatch"].includes(f.flag)) continue;
    const it = one(col, f);
    if (it) out.push(it);
  }
  const rank = (i: RowIssue) => (i.action === "none" ? 2 : r.cells[i.column]?.flag === "need_input" ? 0 : 1);
  return out.sort((a, b) => rank(a) - rank(b));
}
