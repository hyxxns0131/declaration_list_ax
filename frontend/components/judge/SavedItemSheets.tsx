"use client";
// 이전 품목사항 목록(토글) — 누르면 그 품목사항 표가 바로 아래에 열린다. 담당: LSY (12/07)
// 저장된 것은 '어느 신고건의 어느 행'뿐이라, 열 때 지금 검역이력 값(담당자가 고친 값 포함)으로 다시 보인다.
import { useCallback, useEffect, useState } from "react";

import { ItemSheetPanel } from "@/components/judge/ItemSheetPanel";
import { Button } from "@/components/ui/Button";
import { ErrorLine } from "@/components/ui/StateBox";
import { colors, font, space } from "@/components/ui/tokens";
import { deleteSavedItemSheet, listSavedItemSheets, type SavedItemSheet } from "@/lib/api/judge";
import { JUDGE } from "@/lib/text/judge";

const S = JUDGE.itemsPage.saved;

export function SavedItemSheets({ shipperId, reloadKey, onRowChanged }: { shipperId: string; reloadKey: number; onRowChanged: () => void }) {
  const [items, setItems] = useState<SavedItemSheet[] | null>(null);
  const [openId, setOpenId] = useState("");
  const [error, setError] = useState<unknown>(null);
  const load = useCallback(() => {
    listSavedItemSheets(shipperId).then(setItems).catch(setError);
  }, [shipperId]);
  useEffect(() => load(), [load, reloadKey]);

  const remove = async (it: SavedItemSheet) => {
    if (!window.confirm(S.confirmDel(it.name))) return;
    try {
      await deleteSavedItemSheet(it.id);
      if (openId === it.id) setOpenId("");
      load();
    } catch (e) {
      setError(e);
    }
  };

  return (
    <details style={{ borderTop: `1px solid ${colors.border}`, paddingTop: space.sm }}>
      <summary style={{ cursor: "pointer", color: colors.primary, fontWeight: 600, fontSize: font.sm }}>{S.title(items?.length ?? 0)}</summary>
      {error !== null && <ErrorLine error={error} />}
      {items && items.length === 0 && <p style={{ color: colors.muted, fontSize: font.sm }}>{S.empty}</p>}
      <ul style={{ listStyle: "none", padding: 0, margin: `${space.xs}px 0`, display: "grid", gap: 4 }}>
        {items?.map((it) => (
          <li key={it.id} style={{ display: "grid", gap: space.xs }}>
            <div style={{ display: "flex", alignItems: "center", gap: space.sm }}>
              <button
                type="button"
                onClick={() => setOpenId(openId === it.id ? "" : it.id)}
                aria-expanded={openId === it.id}
                style={{ border: 0, background: "none", padding: 0, cursor: "pointer", textAlign: "left", fontSize: font.sm, color: openId === it.id ? colors.brand : colors.text, fontWeight: openId === it.id ? 600 : 400 }}
              >
                {openId === it.id ? "▾" : "▸"} {it.name}
              </button>
              <Button small variant="ghost" onClick={() => void remove(it)}>
                {S.del}
              </Button>
            </div>
            {openId === it.id && (
              <ItemSheetPanel title={it.name} rowIds={it.row_ids} onRowChanged={onRowChanged} onClose={() => setOpenId("")} />
            )}
          </li>
        ))}
      </ul>
    </details>
  );
}
