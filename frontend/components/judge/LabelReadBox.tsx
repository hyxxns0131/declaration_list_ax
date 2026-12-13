"use client";
// 재질 카드 ④ 안: [라벨 읽기] — 카드에는 한 줄 요약(누르면 모달, 12/01 [자세히] 버튼 대신), 자세한 건 모달(11/30).
// 재질 관련 값만 저장·표시. 제조자는 읽은 그때만(저장 안 함), 수출자와 다를 수 있음. 재질 칸은 안 바꿈. 담당: LSY
import { useEffect, useState } from "react";

import { Button } from "@/components/ui/Button";
import { Modal } from "@/components/ui/Modal";
import { ErrorLine } from "@/components/ui/StateBox";
import { colors, font, space } from "@/components/ui/tokens";
import { linkText } from "@/components/judge/SourceDetailButton";
import { JUDGE_COLUMNS } from "@/components/judge/JudgeEvidence";
import { UnknownTermPicker } from "@/components/judge/UnknownTermPicker";
import { patchCell } from "@/lib/api/history";
import {
  getLabel,
  getModelDocs,
  pickModelDoc,
  readLabel,
} from "@/lib/api/judge";
import type { ModelDocs } from "@/lib/types/judge";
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
  const labelValue = s
    ? [...s.code_names].sort((a, b) => a.localeCompare(b, "ko")).join(", ")
    : "";
  const apply = async () => {
    setApplying(true);
    setApplyErr(null);
    try {
      await patchCell(rowId, {
        column: JUDGE_COLUMNS.material,
        value: labelValue,
      });
      setApplyMsg(L.applied);
      onApplied();
    } catch (e) {
      setApplyErr(e);
    } finally {
      setApplying(false);
    }
  };
  return (
    <div
      style={{
        display: "grid",
        gap: space.sm,
        fontSize: font.md,
        lineHeight: 1.6,
      }}
    >
      {view.ok === false && (
        <div style={{ color: colors.needCheck }}>{view.reason}</div>
      )}
      {(view.notes ?? s?.notes ?? []).map((n) => (
        <div key={n} style={{ ...muted, fontSize: font.sm }}>
          {n}
        </div>
      ))}
      {s && (
        <>
          <div
            style={{
              color: s.model_confirmed
                ? colors.ok
                : s.model_optional
                  ? colors.muted
                  : colors.mismatch,
            }}
          >
            {s.model_confirmed
              ? L.modelOk(model)
              : s.model_optional
                ? L.modelSkip
                : L.modelNo(model)}
          </div>
          <section>
            <b>{L.material}</b>
            <div>{s.material_text || "-"}</div>
          </section>
          <section>
            <b>{L.mapped}</b>
            {/* 12/07: 한눈에 — 머리글·고정 칸 너비·코드명 크게·어떻게 정했는지 알약 */}
            <table
              style={{
                width: "auto",
                maxWidth: 620,
                borderCollapse: "separate",
                borderSpacing: 0,
                fontSize: font.sm,
                marginTop: 6,
                border: `1px solid ${colors.border}`,
                borderRadius: 10,
                overflow: "hidden",
              }}
            >
              <thead>
                <tr style={{ color: colors.thText, textAlign: "left" }}>
                  <th style={{ padding: "6px 10px", fontWeight: 600 }}>
                    {L.colLabel}
                  </th>
                  <th aria-hidden style={{ width: 24 }} />
                  <th style={{ padding: "6px 10px", fontWeight: 600 }}>
                    {L.colCode}
                  </th>
                  <th
                    style={{
                      padding: "6px 10px",
                      fontWeight: 600,
                      textAlign: "left",
                    }}
                  >
                    {L.colHow}
                  </th>
                </tr>
              </thead>
              <tbody>
                {s.terms.map((t) => {
                  return (
                    <tr key={t.raw}>
                      <td
                        style={{
                          padding: "8px 10px",
                          borderTop: `1px solid ${colors.border}`,
                          color: colors.approved,
                        }}
                      >
                        {t.raw}
                      </td>
                      <td
                        style={{
                          borderTop: `1px solid ${colors.border}`,
                          color: colors.muted,
                          textAlign: "center",
                        }}
                      >
                        →
                      </td>
                      <td
                        style={{
                          padding: "8px 10px",
                          borderTop: `1px solid ${colors.border}`,
                        }}
                      >
                        {t.code_name && editing !== t.raw ? (
                          <span
                            style={{
                              display: "inline-flex",
                              gap: 8,
                              alignItems: "center",
                            }}
                          >
                            <span
                              style={{
                                display: "inline-block",
                                padding: "4px 12px",
                                borderRadius: 999,
                                background: colors.okSoft,
                                color: colors.ok,
                                fontWeight: 700,
                                fontSize: font.md,
                                whiteSpace: "nowrap",
                              }}
                            >
                              {t.code_name}
                            </span>
                            <Button
                              small
                              variant="ghost"
                              onClick={() => setEditing(t.raw)}
                              title={L.changeHint}
                            >
                              {L.change}
                            </Button>
                          </span>
                        ) : t.covered ? (
                          <span
                            style={{ color: colors.muted, fontSize: font.sm }}
                          >
                            {L.covered}
                          </span>
                        ) : (
                          <UnknownTermPicker
                            shipperId={shipperId}
                            term={t.raw}
                            matched={t.code_name ?? ""}
                            onSaved={onSaved}
                          />
                        )}
                      </td>
                      <td
                        style={{
                          padding: "8px 10px",
                          borderTop: `1px solid ${colors.border}`,
                        }}
                      >
                        <span
                          style={{
                            fontSize: 12,
                            color: colors.muted,
                            whiteSpace: "nowrap",
                          }}
                        >
                          {t.how}
                        </span>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </section>
          <section>
            <b>{L.now}</b>
            <div>
              {view.material_now || "-"}{" "}
              {view.label_warning ? (
                <div style={{ color: colors.mismatch }}>
                  {view.label_warning}
                </div>
              ) : (
                view.material_now && (
                  <span style={{ color: colors.ok }}>✓ {L.same}</span>
                )
              )}
            </div>
            {view.label_warning && labelValue && (
              <div style={{ marginTop: 4, display: "grid", gap: 4 }}>
                {s.unknown.length > 0 ? (
                  <span style={{ color: colors.needCheck, fontSize: font.sm }}>
                    {L.applyUnknown}
                  </span>
                ) : (
                  <span title={L.applyHint}>
                    <Button
                      small
                      onClick={apply}
                      disabled={applying || !!applyMsg}
                    >
                      {L.apply(labelValue)}
                    </Button>
                  </span>
                )}
                {applyMsg && (
                  <span style={{ color: colors.ok, fontSize: font.sm }}>
                    ✓ {applyMsg}
                  </span>
                )}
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
            {s.source && L.source(s.source)} ·{" "}
            {L.readAt(s.read_at.replace("T", " "))}
          </div>
        </>
      )}
    </div>
  );
}

// 실적번호 폴더(B사 등)는 여러 모델 자료가 섞여 있다 → 모델명과 상관없이 폴더의 사진·엑셀·PDF를 모두 보이고
// 담당자가 고른 파일로 읽는다(json은 뺌, 12/07 LSY). 고른 것은 PC 안에 파일 id만 기억(pickModelDoc).
const PICKABLE = new Set(["image", "excel", "other"]);

function DocPicker({
  rowId,
  onRead,
  busy,
}: {
  rowId: string;
  onRead: () => void;
  busy: boolean;
}) {
  const [docs, setDocs] = useState<ModelDocs | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [saving, setSaving] = useState("");
  useEffect(() => {
    getModelDocs(rowId).then(setDocs).catch(setError);
  }, [rowId]);
  if (error !== null) return <ErrorLine error={error} />;
  if (!docs) return <div style={muted}>{L.docsLoading}</div>;
  // 드라이브 폴더 열기 — 화면에 경로(화주 폴더 이름)를 쓰지 않고 링크만 둔다(12/07)
  const link = docs.folder_url ? (
    <a
      href={docs.folder_url}
      target="_blank"
      rel="noreferrer"
      style={{
        justifySelf: "start",
        display: "inline-flex",
        alignItems: "center",
        gap: 6,
        padding: "6px 12px",
        borderRadius: 999,
        border: `1px solid ${colors.primary}`,
        background: colors.primarySoft,
        color: colors.brand,
        fontWeight: 600,
        fontSize: font.sm,
        textDecoration: "none",
        width: "fit-content",
      }}
    >
      📂 {L.openFolder}
    </a>
  ) : null;
  if (docs.basis !== "record") return link; // 모델명 폴더는 그 모델 자료뿐이라 고를 필요 없음
  const files = docs.files.filter((f) => PICKABLE.has(f.kind));
  if (!docs.ok || files.length === 0)
    return (
      <div style={{ ...muted, fontSize: font.sm }}>
        {docs.reason || L.docsNone} {link}
      </div>
    );
  const toggle = async (id: string, keep: boolean) => {
    setSaving(id);
    try {
      await pickModelDoc(rowId, id, keep);
      setDocs(await getModelDocs(rowId));
    } catch (e) {
      setError(e);
    } finally {
      setSaving("");
    }
  };
  const picked = files.filter((f) => f.chosen).length;
  return (
    <section
      style={{
        border: `1px solid ${colors.border}`,
        borderRadius: 8,
        padding: space.sm,
        display: "grid",
        gap: 4,
      }}
    >
      <b>{L.docsTitle(files.length)}</b>
      {link}
      <div
        style={{ display: "grid", gap: 2, maxHeight: 220, overflowY: "auto" }}
      >
        {files.map((f) => (
          <label
            key={f.id}
            style={{
              display: "flex",
              gap: 6,
              alignItems: "center",
              cursor: "pointer",
              fontSize: font.sm,
            }}
          >
            <input
              type="checkbox"
              checked={!!f.chosen}
              disabled={saving !== ""}
              onChange={() => void toggle(f.id, !f.chosen)}
            />
            <span style={{ fontWeight: f.chosen ? 700 : 400 }}>{f.name}</span>
          </label>
        ))}
      </div>
      <div>
        <Button
          variant="primary"
          small
          onClick={onRead}
          disabled={busy || picked === 0}
        >
          {busy ? L.reading : L.readPicked(picked)}
        </Button>
      </div>
    </section>
  );
}

export function LabelReadBox({
  rowId,
  model,
  shipperId,
  onChanged,
  autoRead = false,
  showTitle = true,
}: {
  rowId: string;
  model: string;
  shipperId: string;
  onChanged?: () => void;
  /** true면 열자마자 라벨을 읽는다(버튼 두 번 누르지 않게, 12/07) */
  autoRead?: boolean;
  /** false면 제목을 그리지 않음(창 제목이 이미 같을 때, 12/07) */
  showTitle?: boolean;
}) {
  const [view, setView] = useState<LabelView | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [open, setOpen] = useState(false);

  useEffect(() => {
    setView(null);
    setError(null);
    setOpen(false);
    // 이미 읽은 결과가 있으면 그걸 바로 보여 주고 AI를 다시 부르지 않는다. 없을 때만 바로 읽기(12/07)
    getLabel(rowId)
      .then((v) => {
        setView(v);
        if (!autoRead) return;
        if (!v.stored) void read();
      })
      .catch(setError);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [rowId]);

  async function read() {
    setBusy(true);
    setError(null);
    try {
      const v = await readLabel(rowId);
      setView(v);
      if (!autoRead) setOpen(true); // 읽은 결과는 바로 모달로(바로 읽기 모드는 그 자리에)
      if (v.ok) onChanged?.();
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  }

  const s = view?.stored;
  const detail = view && (
    <>
      {/* 실적번호 폴더라 자료를 못 정했을 때, 또는 실적번호 폴더에서 읽었을 때: 고를 목록 */}
      <DocPicker rowId={rowId} onRead={() => void read()} busy={busy} />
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
    </>
  );
  // 바로 읽기(창 안): 결과 창을 한 번 더 띄우지 않고 이 자리에 다 보인다(12/07)
  if (autoRead)
    return (
      <div style={{ display: "grid", gap: space.sm }}>
        <div
          style={{
            display: "flex",
            alignItems: "center",
            gap: space.sm,
            flexWrap: "wrap",
          }}
        >
          {showTitle && (
            <b style={{ fontSize: font.lg }}>{L.modalTitle(model)}</b>
          )}
          <Button
            small
            onClick={read}
            disabled={busy}
            style={{ marginLeft: "auto" }}
          >
            {busy ? L.reading : s ? L.reread : L.read}
          </Button>
        </div>
        {error !== null && <ErrorLine error={error} />}
        {busy && !view && <div style={muted}>{L.reading}</div>}
        {detail}
      </div>
    );
  return (
    <div
      style={{
        marginTop: space.xs,
        borderTop: `1px solid ${colors.border}`,
        paddingTop: space.xs,
        display: "grid",
        gap: 4,
      }}
    >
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
          <button
            type="button"
            onClick={() => setOpen(true)}
            style={linkText}
            title={L.detail}
          >
            {!s.model_optional || s.model_confirmed ? (
              <span
                style={{
                  color: s.model_confirmed ? colors.ok : colors.mismatch,
                }}
              >
                {s.model_confirmed ? "✓" : "✗"}
              </span>
            ) : null}{" "}
            {s.code_names.join(", ") || "-"}
            {s.unknown.length > 0 && (
              <span style={{ color: colors.needCheck }}>
                {" "}
                · ? {s.unknown.length}
              </span>
            )}
            {view?.label_warning && (
              <span style={{ color: colors.mismatch }}> · ⚠ {L.differ}</span>
            )}
          </button>
        )}
      </div>
      <div style={{ display: "flex", gap: space.xs, flexWrap: "wrap" }}>
        <Button small onClick={read} disabled={busy}>
          {busy ? L.reading : s ? L.reread : L.read}
        </Button>
      </div>
      {open && view && (
        <Modal
          title={`${L.title} · ${model}`}
          onClose={() => setOpen(false)}
          width={560}
        >
          {detail}
        </Modal>
      )}
    </div>
  );
}
