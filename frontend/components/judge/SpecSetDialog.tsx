"use client";
// 세트 나눔 행의 X를 누르면(12/09 LSY): 하나로 합치기 / 세트 전체 지우기 / 취소. 담당: LSY
import { useState } from "react";
import { Button } from "@/components/ui/Button";
import { Modal } from "@/components/ui/Modal";
import { ErrorLine } from "@/components/ui/StateBox";
import { deleteSpecSet, mergeSpecSet } from "@/lib/api/judge";
import { JUDGE } from "@/lib/text/judge";
import type { HistoryRow } from "@/lib/types/history";

const S = JUDGE.specSet;

/** 세트 나눔에 든 행인지(짝 행이거나, 짝 행을 가진 원래 행) — 아니면 0 */
export function specSetSize(row: HistoryRow, all: HistoryRow[]): number {
  const parent = row.parent_row_id ?? row.row_id;
  const kids = all.filter((r) => r.parent_row_id === parent).length;
  return kids ? kids + 1 : 0;
}

export function SpecSetDialog({
  row,
  size,
  onClose,
  onDone,
}: {
  row: HistoryRow;
  size: number;
  onClose: () => void;
  onDone: () => void;
}) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const run = async (fn: (id: string) => Promise<unknown>) => {
    setBusy(true);
    setError(null);
    try {
      await fn(row.row_id);
      onDone();
      onClose();
    } catch (e) {
      setError(e);
      setBusy(false);
    }
  };
  return (
    <Modal
      title={S.title}
      onClose={onClose}
      width={460}
      footer={
        <>
          <Button onClick={onClose} disabled={busy}>
            {S.cancel}
          </Button>
          <Button onClick={() => void run(deleteSpecSet)} disabled={busy} title={S.deleteSetHint}>
            {S.deleteSet}
          </Button>
          <Button variant="primary" onClick={() => void run(mergeSpecSet)} disabled={busy} title={S.mergeHint}>
            {S.merge}
          </Button>
        </>
      }
    >
      <p style={{ margin: 0 }}>{S.body(size)}</p>
      {error !== null && <ErrorLine error={error} />}
    </Modal>
  );
}
