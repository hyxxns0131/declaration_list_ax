"use client";
// 구글 시트에서 지운 행 되돌리기(12/11 LSY). 보관된 행이 없으면 아무것도 그리지 않는다.
import { useCallback, useEffect, useState } from "react";

import { Button } from "@/components/ui/Button";
import { listSheetDeleted, restoreSheetDeleted, type SheetDeletedRow } from "@/lib/api/judge";
import { JUDGE } from "@/lib/text/judge";
import { colors, font, space } from "@/components/ui/tokens";

const T = JUDGE.sheetDeleted;

export function SheetDeletedRows({ shipperId, onRestored }: { shipperId: string; onRestored: () => void }) {
  const [rows, setRows] = useState<SheetDeletedRow[]>([]);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    if (!shipperId) return;
    try {
      setRows((await listSheetDeleted(shipperId)).rows);
    } catch {
      setRows([]);
    }
  }, [shipperId]);

  useEffect(() => {
    void load();
  }, [load]);

  if (rows.length === 0) return null;

  const restore = async (rowId: string) => {
    setBusy(rowId);
    setError(null);
    try {
      await restoreSheetDeleted(shipperId, rowId);
      await load();
      onRestored();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(null);
    }
  };

  return (
    <details style={{ marginTop: space.md, fontSize: font.sm }}>
      <summary style={{ cursor: "pointer", fontWeight: 600 }}>{T.title(rows.length)}</summary>
      <p style={{ color: colors.muted, margin: `${space.sm}px 0` }}>{T.sub}</p>
      {error && <div style={{ color: colors.mismatch }}>{error}</div>}
      {rows.map((r) => (
        <div key={r.row_id} style={{ display: "flex", gap: space.sm, alignItems: "center", padding: "4px 0" }}>
          <span style={{ flex: 1 }}>
            {[r.bl, r.name].filter(Boolean).join(" · ") || r.row_id}{" "}
            <span style={{ color: colors.muted }}>({T.at(r.at)})</span>
          </span>
          <Button variant="soft" disabled={busy !== null} aria-busy={busy === r.row_id} onClick={() => void restore(r.row_id)}>
            {T.restore}
          </Button>
        </div>
      ))}
    </details>
  );
}
