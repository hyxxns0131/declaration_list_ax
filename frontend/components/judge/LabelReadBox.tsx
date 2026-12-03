"use client";
// 재질 카드 ④ 안: [라벨 읽기] — 카드에는 한 줄 요약(누르면 모달, 12/01 [자세히] 버튼 대신), 자세한 건 모달(11/30).
// 재질 관련 값만 저장·표시. 제조자는 읽은 그때만(저장 안 함), 수출자와 다를 수 있음. 재질 칸은 안 바꿈. 담당: LSY
import { useEffect, useState } from "react";

import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { Modal } from "@/components/ui/Modal";
import { ErrorLine } from "@/components/ui/StateBox";
import { colors, font, space } from "@/components/ui/tokens";
import { linkText } from "@/components/judge/SourceDetailButton";
import { JUDGE_COLUMNS } from "@/components/judge/JudgeEvidence";
import { UnknownTermPicker } from "@/components/judge/UnknownTermPicker";
import { patchCell } from "@/lib/api/history";
import { getLabel, readLabel } from "@/lib/api/judge";
import type { LabelView } from "@/lib/api/judge";
import { JUDGE } from "@/lib/text/judge";

const L = JUDGE.detail.label;
const muted = { color: colors.muted } as const;

function LabelDetail({
  view,
  rowId,
  model,
  shipperId,
  onSaved,
  onApplied,
}: {
  view: LabelView;
  rowId: string;
  model: string;
  shipperId: string;
  onSaved: () => void;
  onApplied: () => void;
}) {
  const [editing, setEditing] = useState("");
  const [applying, setApplying] = useState(false);
  const [applyMsg, setApplyMsg] = useState("");
  const [applyErr, setApplyErr] = useState<unknown>(null);
  const s = view.stored;
  // 12/02 기업 피드백: 담당자가 고른 라벨 재질을 최종 재질 칸에 넣는 길. 누를 때만 바꾼다(자동 확정 없음).
  const labelValue = s ? [...s.code_names].sort((a, b) => a.localeCompare(b, "ko")).join(", ") : "";
  const apply = async () => {
    setApplying(true);
    setApplyErr(null);
    try {
      await patchCell(rowId, { column: JUDGE_COLUMNS.material, value: labelValue });
      setApplyMsg(L.applied);
      onApplied();
    } catch (e) {
      setApplyErr(e);
    } finally {
      setApplying(false);
    }
  };
  return (
    <div style={{ display: "grid", gap: space.sm, fontSize: font.md, lineHeight: 1.6 }}>
      {view.ok === false && <div style={{ color: colors.needCheck }}>{view.reason}</div>}
      {(view.notes ?? s?.notes ?? []).map((n) => (
        <div key={n} style={{ ...muted, fontSize: font.sm }}>
          {n}
        </div>
      ))}
      {!s && <div style={muted}>{L.none}</div>}
      {s && (
        <>
          <div style={{ color: s.model_confirmed ? colors.ok : colors.mismatch }}>
            {s.model_confirmed ? L.modelOk(model) : L.modelNo(model)}
          </div>
          <section>
            <b>{L.material}</b>
            <div>{s.material_text || "-"}</div>
          </section>
          <section>
            <b>{L.mapped}</b>
            <table style={{ width: "100%", borderCollapse: "collapse", fontSize: font.sm, marginTop: 4 }}>
              <tbody>
                {s.terms.map((t) => (
                  <tr key={t.raw} style={{ borderTop: `1px solid ${colors.border}` }}>
                    <td style={{ padding: 4 }}>{t.raw}</td>
                    <td style={{ padding: 4 }}>→</td>
                    <td style={{ padding: 4 }}>
                      {t.code_name && editing !== t.raw ? (
                        <span style={{ display: "inline-flex", gap: 6, alignItems: "center" }}>
                          <Badge tone="ok">{t.code_name}</Badge>
                          <button type="button" onClick={() => setEditing(t.raw)} style={linkText} title={L.changeHint}>
                            {L.change}
                          </button>
                        </span>
                      ) : (
                        <UnknownTermPicker shipperId={shipperId} term={t.raw} matched={t.code_name ?? ""} onSaved={onSaved} />
                      )}
                    </td>
                    <td style={{ padding: 4, ...muted }}>{t.how}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </section>
          <section>
            <b>{L.now}</b>
            <div>
              {view.material_now || "-"}{" "}
              {view.label_warning ? (
                <div style={{ color: colors.mismatch }}>{view.label_warning}</div>
              ) : (
                view.material_now && <span style={{ color: colors.ok }}>✓ {L.same}</span>
              )}
            </div>
            {view.label_warning && labelValue && (
              <div style={{ marginTop: 4, display: "grid", gap: 4 }}>
                {s.unknown.length > 0 ? (
                  <span style={{ color: colors.needCheck, fontSize: font.sm }}>{L.applyUnknown}</span>
                ) : (
                  <span title={L.applyHint}>
                    <Button small onClick={apply} disabled={applying || !!applyMsg}>
                      {L.apply(labelValue)}
                    </Button>
                  </span>
                )}
                {applyMsg && <span style={{ color: colors.ok, fontSize: font.sm }}>✓ {applyMsg}</span>}
                {applyErr !== null && <ErrorLine error={applyErr} />}
              </div>
            )}
          </section>
          {view.maker !== undefined && (
            <section>
              <b>{L.maker}</b>
              <div>
                {view.maker || "-"} <span style={muted}>· {L.makerDoc}: </span>
                {view.maker_doc || "-"}
              </div>
              <div style={{ ...muted, fontSize: font.sm }}>{L.makerNote}</div>
            </section>
          )}
          <div style={{ ...muted, fontSize: font.sm }}>
            {s.source && L.source(s.source)} · {L.readAt(s.read_at.replace("T", " "))}
          </div>
        </>
      )}
      <div style={{ ...muted, fontSize: font.sm }}>{L.privacy}</div>
    </div>
  );
}

export function LabelReadBox({
  rowId,
  model,
  shipperId,
  onChanged,
}: {
  rowId: string;
  model: string;
  shipperId: string;
  onChanged?: () => void;
}) {
  const [view, setView] = useState<LabelView | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [open, setOpen] = useState(false);

  useEffect(() => {
    setView(null);
    setError(null);
    setOpen(false);
    getLabel(rowId).then(setView).catch(setError);
  }, [rowId]);

  const read = async () => {
    setBusy(true);
    setError(null);
    try {
      const v = await readLabel(rowId);
      setView(v);
      setOpen(true); // 읽은 결과는 바로 모달로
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
      <b>{L.title}</b>
      {error !== null && <ErrorLine error={error} />}
      <div style={{ fontSize: font.sm }}>
        {!s && view?.ok !== false && <span style={muted}>{L.notYet}</span>}
        {!s && view?.ok === false && (
          <button type="button" onClick={() => setOpen(true)} style={linkText}>
            {view.reason}
          </button>
        )}
        {s && (
          <button type="button" onClick={() => setOpen(true)} style={linkText} title={L.detail}>
            <span style={{ color: s.model_confirmed ? colors.ok : colors.mismatch }}>{s.model_confirmed ? "✓" : "✗"}</span>{" "}
            {s.code_names.join(", ") || "-"}
            {s.unknown.length > 0 && <span style={{ color: colors.needCheck }}> · ? {s.unknown.length}</span>}
            {view?.label_warning && <span style={{ color: colors.mismatch }}> · ⚠ {L.differ}</span>}
          </button>
        )}
      </div>
      <div style={{ display: "flex", gap: space.xs, flexWrap: "wrap" }}>
        <Button small onClick={read} disabled={busy}>
          {busy ? L.reading : s ? L.reread : L.read}
        </Button>
      </div>
      {open && view && (
        <Modal title={`${L.title} · ${model}`} onClose={() => setOpen(false)} width={560}>
          <LabelDetail
            view={view}
            rowId={rowId}
            model={model}
            shipperId={shipperId}
            onSaved={() => getLabel(rowId).then(setView).catch(setError)}
            onApplied={() => {
              getLabel(rowId).then(setView).catch(setError);
              onChanged?.();
            }}
          />
        </Modal>
      )}
    </div>
  );
}
