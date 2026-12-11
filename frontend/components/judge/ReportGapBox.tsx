"use client";
// 성적서에 없는 시험 항목(비소 등) 직접 넣기 — 재질 구분 근거 창 안(12/09 LSY). 담당: LSY
// 근거 ref 모양: report_gap|실적번호|재질|항목|공전 기준값|단위 (백엔드 judge_row.REPORT_GAP)
import { useState } from "react";

import { Button } from "@/components/ui/Button";
import { colors, font, space } from "@/components/ui/tokens";
import { deleteReportItem, putReportItem } from "@/lib/api/judge";
import { JUDGE } from "@/lib/text/judge";

export const REPORT_GAP = "report_gap|";

export function parseGap(ref: string) {
  const [, record_no = "", material = "", item = "", limit = "", unit = ""] = ref.split("|");
  return { record_no, material, item, limit, unit };
}

type Props = {
  shipperId: string;
  gapRef: string;
  entered: boolean; // 이미 담당자가 넣은 항목이면 지우기만
  confirmed?: boolean; // 칸이 이미 확정됨 → 지울 때 확정 값도 같이 풀어 다시 판단되게(12/11)
  clearConfirmed?: () => Promise<unknown>;
  onSaved: () => void;
};

export function ReportGapBox({ shipperId, gapRef, entered, confirmed, clearConfirmed, onSaved }: Props) {
  const g = parseGap(gapRef);
  const [limit, setLimit] = useState(g.limit);
  const [result, setResult] = useState("");
  const [memo, setMemo] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const T = JUDGE.reportGap;
  const key = { shipper_id: shipperId, record_no: g.record_no, material: g.material, item: g.item };

  const run = async (fn: () => Promise<unknown>) => {
    setBusy(true);
    setErr("");
    try {
      await fn();
      onSaved();
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e));
      setBusy(false);
    }
  };
  const save = () => {
    const n = Number(limit);
    if (!limit.trim() || Number.isNaN(n) || !result.trim()) {
      setErr(T.need);
      return;
    }
    void run(() => putReportItem({ ...key, limit: n, result: result.trim(), memo: memo.trim() }));
  };
  const remove = () => {
    if (!window.confirm(confirmed ? T.removeConfirmFinal : T.removeConfirm)) return;
    void run(async () => {
      if (confirmed && clearConfirmed) await clearConfirmed();
      await deleteReportItem(key);
    });
  };

  const box = {
    border: `1px solid ${colors.needCheck}`,
    borderRadius: 6,
    padding: space.sm,
    marginTop: space.xs,
    fontSize: font.sm,
    display: "flex",
    flexWrap: "wrap" as const,
    gap: space.sm,
    alignItems: "center",
  };
  if (entered) {
    return (
      <div style={box}>
        <span>{T.entered(g.item)}</span>
        <Button disabled={busy} onClick={remove}>
          {T.remove}
        </Button>
      </div>
    );
  }
  return (
    <div style={box}>
      <strong>{T.title(g.item)}</strong>
      <label>
        {T.limit}{" "}
        <input aria-label={T.limit} value={limit} onChange={(e) => setLimit(e.target.value)} size={6} />
      </label>
      <label>
        {T.result}{" "}
        <input aria-label={T.result} value={result} onChange={(e) => setResult(e.target.value)} size={6} />
      </label>
      {g.unit && <span>{g.unit}</span>}
      <input
        aria-label={T.memo}
        placeholder={T.memo}
        value={memo}
        onChange={(e) => setMemo(e.target.value)}
        style={{ flex: "1 1 160px" }}
      />
      <Button disabled={busy} onClick={save}>
        {busy ? T.saving : T.save}
      </Button>
      {err && <span style={{ color: colors.needCheck, width: "100%" }}>{err}</span>}
    </div>
  );
}
