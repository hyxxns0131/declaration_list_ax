"use client";
// 신고건 묶고 풀기 편집 모드(12/09 LSY): 화면에서만 옮기고 [저장] 때 한 번에 기존 API(/history/groups/move)로 저장 → 원래 표로.
// 행 끌어 다른 신고건에 놓기 · 고른 행 새 신고건으로 · 신고건끼리 합치기 · 되돌리기. 승인 행은 못 옮김. 담당: LSY
import { useMemo, useState } from "react";
import type { DragEvent } from "react";
import { Button } from "@/components/ui/Button";
import { ErrorLine } from "@/components/ui/StateBox";
import { colors, font, space } from "@/components/ui/tokens";
import { moveToGroup } from "@/lib/api/history";
import { shown } from "@/lib/format";
import { JUDGE } from "@/lib/text/judge";
import type { Declaration, HistoryRow } from "@/lib/types/history";

const G = JUDGE.groupEdit;
// 상자 안 행에 보여 줄 칸(어느 행인지 알아볼 만큼만)
const SHOW = [
  "한글 제품명(모델넘버)",
  "재질 (재질 코드명으로 작성, 가나다 순으로 기재)",
  "제조사",
  "실적접수번호 (승인일)",
  "모선명",
];
const NEW = "new:"; // 화면에서만 만든 새 신고건 열쇠

type Draft = Record<string, string>; // row_id → 신고건 열쇠(declaration_id 또는 new:N)

export function GroupEditor({
  shipperId,
  rows,
  decls,
  onDone,
}: {
  shipperId: string;
  rows: HistoryRow[];
  decls: Declaration[];
  /** saved=true면 저장함(부모가 다시 읽기). before = 저장 전 손 묶음(되돌리기용) */
  onDone: (saved: boolean, before?: Record<string, string | null>) => void;
}) {
  const byId = useMemo(() => new Map(rows.map((r) => [r.row_id, r])), [rows]);
  const start: Draft = useMemo(() => {
    const d: Draft = {};
    decls.forEach((dc) =>
      dc.row_ids.forEach(
        (id) => byId.has(id) && !d[id] && (d[id] = dc.declaration_id),
      ),
    );
    return d;
  }, [decls, byId]);
  const [draft, setDraft] = useState<Draft>(start);
  const [history, setHistory] = useState<Draft[]>([]);
  const [picked, setPicked] = useState<string[]>([]);
  const [newCount, setNewCount] = useState(0);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [note, setNote] = useState("");
  const [over, setOver] = useState("");

  const locked = (id: string) => byId.get(id)?.status === "승인";
  const change = (fn: (d: Draft) => Draft) => {
    setHistory((h) => [...h.slice(-49), draft]);
    setDraft(fn);
    setPicked([]);
  };
  const moveRows = (ids: string[], key: string) =>
    change((d) => {
      const n = { ...d };
      ids.filter((id) => !locked(id)).forEach((id) => (n[id] = key));
      return n;
    });
  const newBox = (ids: string[]) => {
    const key = `${NEW}${newCount + 1}`;
    setNewCount((c) => c + 1);
    moveRows(ids, key);
  };
  const mergeInto = (from: string, into: string) =>
    change((d) => {
      const n = { ...d };
      Object.keys(n).forEach(
        (id) => n[id] === from && !locked(id) && (n[id] = into),
      );
      return n;
    });

  // 상자 순서: 원래 신고건 순서, 새 신고건은 뒤
  const boxes = useMemo(() => {
    const order = [...decls.map((d) => d.declaration_id)];
    Object.values(draft).forEach((k) => !order.includes(k) && order.push(k));
    return order
      .map((key) => ({
        key,
        ids: Object.keys(draft).filter((id) => draft[id] === key),
      }))
      .filter((b) => b.ids.length);
  }, [decls, draft]);
  const nameOf = (key: string) => {
    const i = decls.findIndex((d) => d.declaration_id === key);
    return i >= 0
      ? JUDGE.finalEdit.group(i + 1)
      : G.newBox(Number(key.slice(NEW.length)));
  };
  const changed = Object.keys(draft).filter((id) => draft[id] !== start[id]);

  const save = async () => {
    setBusy(true);
    setError(null);
    const before = Object.fromEntries(
      rows.map((r) => [r.row_id, r.group_override ?? null]),
    );
    const byTarget = new Map<string, string[]>();
    changed.forEach((id) =>
      byTarget.set(draft[id], [...(byTarget.get(draft[id]) ?? []), id]),
    );
    let done = 0;
    try {
      for (const [key, ids] of byTarget) {
        // 기존 신고건이면 그리로, 화면에서 만든 새 신고건이면 "new"(한 번에 같이 보내 한 신고건이 되게)
        await moveToGroup(shipperId, ids, key.startsWith(NEW) ? "new" : key);
        done += ids.length;
      }
      onDone(true, before);
    } catch (e) {
      // 일부만 저장됐을 수 있음 → 어디까지 됐는지 알리고, 닫을 때 다시 읽는다
      setError(e);
      setNote(G.partial(done, changed.length));
      setBusy(false);
    }
  };

  const onDrop = (e: DragEvent, key: string) => {
    e.preventDefault();
    setOver("");
    const ids = e.dataTransfer.getData("text/plain").split(",").filter(Boolean);
    if (ids.length) moveRows(ids, key);
  };

  return (
    <div
      style={{
        display: "grid",
        gap: space.sm,
        border: `2px solid ${colors.primary}`,
        borderRadius: 8,
        padding: space.sm,
      }}
    >
      <div
        style={{
          display: "flex",
          gap: space.sm,
          alignItems: "center",
          flexWrap: "wrap",
        }}
      >
        <b>{G.title}</b>
        <span style={{ fontSize: font.sm, color: colors.muted }}>{G.hint}</span>
      </div>
      <div
        style={{
          display: "flex",
          gap: space.sm,
          alignItems: "center",
          flexWrap: "wrap",
        }}
      >
        <Button
          small
          disabled={!picked.length || busy}
          onClick={() => newBox(picked)}
          title={JUDGE.finalEdit.splitHint}
        >
          {G.toNew(picked.length)}
        </Button>
        <Button
          small
          disabled={!history.length || busy}
          onClick={() => {
            setDraft(history[history.length - 1]);
            setHistory((h) => h.slice(0, -1));
          }}
        >
          {G.undo}
        </Button>
        <span style={{ flex: 1 }} />
        <span
          style={{
            fontSize: font.sm,
            color: changed.length ? colors.text : colors.muted,
          }}
        >
          {G.changed(changed.length)}
        </span>
        <Button small disabled={busy} onClick={() => onDone(!!note)}>
          {G.cancel}
        </Button>
        <Button
          small
          variant="primary"
          disabled={!changed.length || busy}
          onClick={() => void save()}
        >
          {busy ? G.saving : G.save}
        </Button>
      </div>
      {error !== null && <ErrorLine error={error} />}
      {note && (
        <div style={{ color: colors.mismatch, fontSize: font.sm }}>{note}</div>
      )}
      <div
        style={{
          display: "grid",
          gap: space.sm,
          maxHeight: "70vh",
          overflow: "auto",
        }}
      >
        {boxes.map((b) => (
          <section
            key={b.key}
            onDragOver={(e) => {
              e.preventDefault();
              setOver(b.key);
            }}
            onDragLeave={() => setOver((o) => (o === b.key ? "" : o))}
            onDrop={(e) => onDrop(e, b.key)}
            style={{
              border: `1px solid ${over === b.key ? colors.primary : colors.border}`,
              background: over === b.key ? "#eef4fd" : undefined,
              borderRadius: 6,
              padding: space.xs,
            }}
          >
            <div
              style={{
                display: "flex",
                gap: space.sm,
                alignItems: "center",
                flexWrap: "wrap",
                fontSize: font.sm,
              }}
            >
              <b>{nameOf(b.key)}</b>
              <span style={{ color: colors.muted }}>
                {G.rows(b.ids.length)}
              </span>
              {boxes.length > 1 && (
                <label>
                  {G.mergeTo}{" "}
                  <select
                    value=""
                    disabled={busy}
                    onChange={(e) =>
                      e.target.value && mergeInto(b.key, e.target.value)
                    }
                  >
                    <option value="">-</option>
                    {boxes
                      .filter((o) => o.key !== b.key)
                      .map((o) => (
                        <option key={o.key} value={o.key}>
                          {nameOf(o.key)}
                        </option>
                      ))}
                  </select>
                </label>
              )}
            </div>
            <table
              style={{
                width: "100%",
                borderCollapse: "collapse",
                fontSize: font.sm,
              }}
            >
              <tbody>
                {b.ids.map((id) => {
                  const r = byId.get(id);
                  if (!r) return null;
                  const lock = locked(id);
                  const moved = draft[id] !== start[id];
                  return (
                    <tr
                      key={id}
                      draggable={!lock && !busy}
                      onDragStart={(e) => {
                        const ids = picked.includes(id) ? picked : [id];
                        e.dataTransfer.setData("text/plain", ids.join(","));
                      }}
                      style={{
                        cursor: lock ? "not-allowed" : "grab",
                        color: lock ? colors.muted : undefined,
                        background: moved ? "#fff7e0" : undefined,
                        borderTop: `1px solid ${colors.border}`,
                      }}
                      title={lock ? G.locked : G.drag}
                    >
                      <td style={{ width: 28 }}>
                        <input
                          type="checkbox"
                          disabled={lock || busy}
                          checked={picked.includes(id)}
                          aria-label={G.pick}
                          onChange={() =>
                            setPicked((p) =>
                              p.includes(id)
                                ? p.filter((x) => x !== id)
                                : [...p, id],
                            )
                          }
                        />
                      </td>
                      {SHOW.map((c) => (
                        <td
                          key={c}
                          style={{
                            padding: "2px 6px",
                            whiteSpace: "nowrap",
                            overflow: "hidden",
                            textOverflow: "ellipsis",
                            maxWidth: 260,
                          }}
                        >
                          {String(
                            shown(r.cells[c]) ?? (c === SHOW[0] ? r.model : ""),
                          ) || "-"}
                        </td>
                      ))}
                      <td style={{ width: 60, color: colors.primary }}>
                        {moved ? G.movedMark : lock ? G.lockedMark : ""}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </section>
        ))}
      </div>
    </div>
  );
}
