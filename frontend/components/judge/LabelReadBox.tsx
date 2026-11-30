"use client";
// 재질 카드 ④ 안: [라벨 읽기] — 모델 폴더 라벨에서 재질을 읽어 재질 코드명으로 맞춘 결과(11/30).
// 재질 관련 값만 저장·표시. 제조자는 읽은 그때만(저장 안 함), 수출자와 다를 수 있음. 재질 칸은 안 바꿈. 담당: LSY
import { useEffect, useState } from "react";

import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { ErrorLine } from "@/components/ui/StateBox";
import { colors, font, space } from "@/components/ui/tokens";
import { getLabel, readLabel } from "@/lib/api/judge";
import type { LabelView } from "@/lib/api/judge";
import { JUDGE } from "@/lib/text/judge";

const L = JUDGE.detail.label;

export function LabelReadBox({ rowId, model, onChanged }: { rowId: string; model: string; onChanged?: () => void }) {
  const [view, setView] = useState<LabelView | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);

  useEffect(() => {
    setView(null);
    setError(null);
    getLabel(rowId).then(setView).catch(setError);
  }, [rowId]);

  const read = async () => {
    setBusy(true);
    setError(null);
    try {
      const v = await readLabel(rowId);
      setView(v);
      if (v.ok) onChanged?.();
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  };

  const s = view?.stored;
  return (
    <div style={{ marginTop: space.xs, borderTop: `1px solid ${colors.border}`, paddingTop: space.xs, display: "grid", gap: 4 }}>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: space.xs }}>
        <b>{L.title}</b>
        <Button small onClick={read} disabled={busy}>
          {busy ? L.reading : s ? L.reread : L.read}
        </Button>
      </div>
      {error !== null && <ErrorLine error={error} />}
      {view && view.ok === false && <div style={{ color: colors.needCheck }}>{view.reason}</div>}
      {(view?.notes ?? s?.notes ?? []).map((n) => (
        <div key={n} style={{ color: colors.muted, fontSize: font.sm }}>
          {n}
        </div>
      ))}
      {view && !s && view.ok !== false && <div style={{ color: colors.muted }}>{L.none}</div>}
      {s && (
        <>
          <div style={{ color: s.model_confirmed ? colors.ok : colors.mismatch }}>
            {s.model_confirmed ? L.modelOk(model) : L.modelNo(model)}
          </div>
          <div>
            <span style={{ color: colors.muted }}>{L.material}: </span>
            {s.material_text || "-"}
          </div>
          <div style={{ display: "flex", gap: 4, flexWrap: "wrap", alignItems: "center" }}>
            <span style={{ color: colors.muted }}>{L.mapped}: </span>
            {s.code_names.map((c) => (
              <Badge key={c} tone="ok">
                {c}
              </Badge>
            ))}
            {s.unknown.map((u) => (
              <Badge key={u} tone="needCheck" title={L.unknown}>
                ? {u}
              </Badge>
            ))}
          </div>
          <div>
            <span style={{ color: colors.muted }}>{L.now}: </span>
            {view?.material_now || "-"}{" "}
            {view?.label_warning ? (
              <span style={{ color: colors.mismatch }}>{view.label_warning}</span>
            ) : (
              view?.material_now && <span style={{ color: colors.ok }}>✓ {L.same}</span>
            )}
          </div>
          {view?.maker !== undefined && (
            <div style={{ fontSize: font.sm }}>
              <div>
                <span style={{ color: colors.muted }}>{L.maker}: </span>
                {view.maker || "-"} · <span style={{ color: colors.muted }}>{L.makerDoc}: </span>
                {view.maker_doc || "-"}
              </div>
              <div style={{ color: colors.muted }}>{L.makerNote}</div>
            </div>
          )}
          <div style={{ color: colors.muted, fontSize: font.sm }}>
            {s.source && L.source(s.source)} · {L.readAt(s.read_at.replace("T", " "))}
            {typeof view?.dropped === "number" && view.dropped > 0 && ` · ${L.dropped(view.dropped)}`}
          </div>
        </>
      )}
      <div style={{ color: colors.muted, fontSize: font.sm }}>{L.privacy}</div>
    </div>
  );
}
