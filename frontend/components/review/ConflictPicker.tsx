"use client";
// ③ 서류끼리 다른 칸(빨강)을 누르면 뜨는 작은 고르기 창(HS 요청 12/01: ② 단계를 없애고 ③에서 바로 고른다).
// 서류별 값(인보이스·패킹리스트·B/L·유니패스)과 출처 글자를 보여 주고, 하나를 누르면 PATCH /history/{row_id}/resolve로 바로 저장.
// 다른 칸은 고치지 않는다(③ 규칙: 서류끼리 다른 칸 고르기·신고건 조정만). 담당: KHS
import { useEffect, useState } from "react";

import { LIST_BLUE } from "@/components/review/listUi";
import { colors, font, space } from "@/components/ui/tokens";
import { getReview, resolveRow } from "@/lib/api/history";
import { fmtNumber } from "@/lib/format";
import { PICKER } from "@/lib/text/review";
import type { PickKey, ReviewItem } from "@/lib/types/history";

const SOURCES: PickKey[] = ["CI", "PL", "BL", "UNIPASS"];

export function ConflictPicker({
  rowId,
  column,
  x,
  y,
  onClose,
  onSaved,
  onDetail,
}: {
  rowId: string;
  column: string;
  x: number;
  y: number;
  onClose: () => void;
  onSaved: () => void;
  onDetail: () => void;
}) {
  const [item, setItem] = useState<ReviewItem | null | undefined>(undefined);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");

  useEffect(() => {
    getReview(rowId)
      .then((r) => setItem(r.items.find((i) => i.cell === column && i.different) ?? null))
      .catch((e) => setErr(e instanceof Error ? e.message : String(e)));
  }, [rowId, column]);

  const pick = async (source: PickKey) => {
    if (!item) return;
    setBusy(true);
    try {
      await resolveRow(rowId, [{ item: item.item, source, memo: "" }]);
      onSaved();
      onClose();
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e));
      setBusy(false);
    }
  };

  const show = (v: unknown) => (v === null || v === undefined || v === "" ? "" : typeof v === "number" ? fmtNumber(v, 3) : String(v));
  const left = Math.min(x, (typeof window !== "undefined" ? window.innerWidth : 1200) - 340);

  return (
    <>
      <div onClick={onClose} style={{ position: "fixed", inset: 0, zIndex: 40 }} aria-hidden />
      <div
        role="dialog"
        aria-label={PICKER.title(column.split(" (")[0])}
        style={{ position: "fixed", left: Math.max(8, left), top: y + 8, zIndex: 41, width: 320, background: "#fff", border: `2px solid ${colors.mismatch}`, borderRadius: 12, padding: space.sm, boxShadow: "0 8px 24px rgba(0,0,0,.15)" }}
      >
        <div style={{ fontWeight: 800, color: colors.mismatch, fontSize: font.md }}>■ {PICKER.title(column.split(" (")[0])}</div>
        <div style={{ fontSize: 12, color: colors.muted, margin: "2px 0 6px" }}>{PICKER.sub}</div>
        {item === undefined && !err && <div style={{ fontSize: font.sm }}>{PICKER.loading}</div>}
        {item === null && <div style={{ fontSize: font.sm }}>{PICKER.none}</div>}
        {err && <div style={{ color: colors.mismatch, fontSize: font.sm }}>{err}</div>}
        {item && (
          <div style={{ display: "grid", gap: 6 }}>
            {SOURCES.filter((s) => show(item[s]) !== "").map((s) => (
              <button
                key={s}
                type="button"
                disabled={busy}
                onClick={() => pick(s)}
                style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: space.sm, padding: "8px 10px", borderRadius: 10, border: `2px solid ${LIST_BLUE}`, background: "#fff", cursor: busy ? "wait" : "pointer", textAlign: "left" }}
              >
                <span style={{ fontSize: 12, fontWeight: 700, color: colors.muted, whiteSpace: "nowrap" }}>{PICKER.src[s]}</span>
                <span style={{ fontWeight: 800, color: colors.text }}>{show(item[s])}</span>
                <span style={{ fontSize: 12, fontWeight: 800, color: LIST_BLUE, whiteSpace: "nowrap" }}>{PICKER.use}</span>
              </button>
            ))}
            {item.ai?.what && <div style={{ fontSize: 12, color: colors.needCheck }}>AI: {item.ai.what}</div>}
          </div>
        )}
        <div style={{ display: "flex", justifyContent: "space-between", marginTop: 8 }}>
          <button type="button" onClick={onDetail} style={{ border: "none", background: "none", color: LIST_BLUE, cursor: "pointer", fontSize: 12, padding: 0 }}>
            {PICKER.detail}
          </button>
          <button type="button" onClick={onClose} style={{ border: "none", background: "none", color: colors.muted, cursor: "pointer", fontSize: 12, padding: 0 }}>
            {PICKER.close}
          </button>
        </div>
      </div>
    </>
  );
}
