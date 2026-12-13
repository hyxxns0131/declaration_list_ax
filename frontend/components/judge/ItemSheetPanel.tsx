"use client";
// 신고건 하나의 '수입신고서 입력용' 품목사항 — 검역이력 표에서 신고건의 [품목사항]을 누르면 표 위에 펼침(12/02 기업 피드백 B안).
// 위: 공통사항 — UNIPASS 수입신고서 입력 순서(매뉴얼 2020.8): 해외제조업소(공통사항) → 접수번호(실적, 여러 개면 콤마) → B/L번호(품목사항 공통정보) → 재질(성분·재질 탭) 칸을 누르면 복사. 아래: 유니패스 품목사항 15칸 순서 표.
// 표는 엑셀처럼 — 칸 고르기·방향키·Tab·Enter 이동, Shift 범위, Ctrl+C 복사, F2·더블클릭·바로 입력으로 수정(제품명·한글명·수량·순중량만).
// 고친 값은 검역이력 같은 칸의 확정 값(final_value)이 된다 → 검역이력 표·엑셀·드라이브 시트에 같은 값. 담당: LSY
import { InfoTip } from "@/components/judge/InfoTip";
import type { ReactNode } from "react";
import { useCallback, useEffect, useRef, useState } from "react";

import { Button } from "@/components/ui/Button";
import { ErrorLine, Skeleton } from "@/components/ui/StateBox";
import { colors, font, radius, space } from "@/components/ui/tokens";
import { toTsv, useSheetGrid } from "@/components/judge/useSheetGrid";

import { patchCell } from "@/lib/api/history";
import { previewItemSheet } from "@/lib/api/judge";
import { JUDGE } from "@/lib/text/judge";
import type { HistoryRow } from "@/lib/types/history";
import type { ItemSheetPreview } from "@/lib/types/judge";

const SEL_HEAD = "#c9dcf7"; // 고른 열 머리글(12/09)


const P = JUDGE.itemPanel;
// 품목사항 칸 → 검역이력 칸(고칠 수 있는 칸만). 나머지(대표품목·과세가격·화물관리번호)는 계산 값이라 원래 칸에서 고친다.
const EDIT_COL: Record<number, { column: string; num: boolean }> = {
  0: { column: "영문 제품명", num: false },
  1: { column: "한글 제품명(모델넘버)", num: false },
  3: { column: "카톤 수", num: true },
  4: { column: "순중량", num: true },
};
const SHOW = 9; // 가공·소비·도축 기간 6칸은 기구·용기에 쓰지 않아 화면에서는 뺀다(복사·엑셀에는 15칸 그대로)

async function copyText(text: string) {
  try {
    await navigator.clipboard.writeText(text);
  } catch {
    const ta = document.createElement("textarea");
    ta.value = text;
    document.body.appendChild(ta);
    ta.select();
    document.execCommand("copy");
    ta.remove();
  }
}

function CopyChip({ label, value }: { label: string; value: string }) {
  const [done, setDone] = useState(false);
  if (!value) return null;
  return (
    <button
      type="button"
      title={P.copyHint}
      onClick={() => {
        void copyText(value);
        setDone(true);
        window.setTimeout(() => setDone(false), 1000);
      }}
      style={{
        border: `1px solid ${colors.border}`,
        background: done ? colors.okSoft : colors.bg,
        borderRadius: radius,
        padding: "4px 8px",
        cursor: "copy",
        fontSize: font.sm,
        textAlign: "left",
      }}
    >
      <span style={{ color: colors.muted }}>{label}</span> <b>{value}</b> {done ? "✓" : "⧉"}
    </button>
  );
}

/** 시트 열기·전체 복사 버튼 테두리: 기본보다 살짝 진하게(12/07) */
export const ACTION_BORDER = "#c3cedc";

export function ItemSheetPanel({
  title,
  rowIds,
  onRowChanged,
  onClose,
  actions,
  showHelp = true,
}: {
  title: string;
  rowIds: string[];
  onRowChanged: (row: HistoryRow) => void;
  onClose: () => void;
  /** 버튼 줄 앞에 같이 둘 버튼(품목사항 만들기·시트 열기 등, 12/07 LSY: 버튼 한 줄로) */
  actions?: ReactNode;
  /** ⓘ 사용법을 이 표에 둘지(여러 표를 한 화면에 둘 때는 위에 한 번만, 12/09) */
  showHelp?: boolean;
}) {
  const [data, setData] = useState<ItemSheetPreview | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [edit, setEdit] = useState<{ r: number; c: number; text: string } | null>(null);
  const [saving, setSaving] = useState(false);
  const [copiedAll, setCopiedAll] = useState(false);
  const key = rowIds.join(",");
  // Ctrl+Z 되돌리기(12/03): 고치기 전 화면 값을 쌓아 둔다. 그 값이 프로그램 값과 같으면 확정 값을 지워 되돌림
  const undoRef = useRef<{ rowId: string; column: string; prev: string; num: boolean }[]>([]);
  const undo = async () => {
    const u = undoRef.current.pop();
    if (!u) return;
    setSaving(true);
    setError(null);
    try {
      const t = u.prev.trim().replace(/,/g, "");
      const value = u.num && t && Number.isFinite(Number(t)) ? Number(t) : u.prev.trim();
      let updated = await patchCell(u.rowId, { column: u.column, value });
      const ai = updated.cells[u.column]?.ai_value;
      if (ai != null && String(ai).trim() === String(value).trim()) updated = await patchCell(u.rowId, { column: u.column, clear: true });
      onRowChanged(updated);
      load();
    } catch (e) {
      setError(e);
    } finally {
      setSaving(false);
    }
  };

  const load = useCallback(() => {
    setError(null);
    previewItemSheet(rowIds).then(setData).catch(setError);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key]);
  useEffect(() => {
    setData(null);
    load();
  }, [load]);

  const values = (data?.rows ?? []).map((r) => r.slice(0, SHOW));
  const grid = useSheetGrid(values, ({ r, c }) => {
    if (EDIT_COL[c]) setEdit({ r, c, text: values[r]?.[c] ?? "" });
  }, (data?.headers ?? []).slice(0, SHOW));

  const save = async (move: "down" | "right" | "left" | null) => {
    if (!edit || !data?.row_ids) return;
    const { r, c, text } = edit;
    setEdit(null);
    const target = EDIT_COL[c];
    const rowId = data.row_ids[r];
    if (target && rowId && text.trim() !== (values[r]?.[c] ?? "").trim()) {
      setSaving(true);
      try {
        const t = text.trim().replace(/,/g, "");
        const value = target.num && t && Number.isFinite(Number(t)) ? Number(t) : text.trim();
        undoRef.current.push({ rowId, column: target.column, prev: values[r]?.[c] ?? "", num: target.num });
        if (undoRef.current.length > 50) undoRef.current.shift();
        const updated = await patchCell(rowId, { column: target.column, value });
        onRowChanged(updated);
        load();
      } catch (e) {
        setError(e);
      } finally {
        setSaving(false);
      }
    }
    const next = move === "down" ? { r: r + 1, c } : move === "right" ? { r, c: c + 1 } : move === "left" ? { r, c: c - 1 } : { r, c };
    const nr = Math.max(0, Math.min(values.length - 1, next.r));
    const nc = Math.max(0, Math.min(SHOW - 1, next.c));
    window.setTimeout(() => {
      grid.ref.current?.querySelector<HTMLElement>(`:scope > tbody > tr > [data-r="${nr}"][data-c="${nc}"]`)?.focus();
    }, 0);
  };

  const copyAll = () => {
    if (!data) return;
    void copyText(toTsv(data.rows));
    setCopiedAll(true);
    window.setTimeout(() => setCopiedAll(false), 1200);
  };

  const k = data?.key;
  return (
    <section
      aria-label={P.label}
      style={{ border: `2px solid ${colors.primary}`, borderRadius: radius + 2, padding: space.sm, marginBottom: space.sm, background: colors.bg }}
    >
      <div style={{ display: "flex", alignItems: "center", gap: space.sm, flexWrap: "wrap" }}>
        <b style={{ fontSize: font.lg }}>{P.title(title)}</b>
        {data && (
          <span style={{ color: data.ok ? colors.ok : colors.mismatch, fontSize: font.sm }}>
            {data.ok ? `✅ ${P.ok}` : `⚠ ${data.reasons.join(" / ")}`}
          </span>
        )}
        {saving && <span style={{ color: colors.muted, fontSize: font.sm }}>{P.saving}</span>}
        <span style={{ marginLeft: "auto", display: "flex", gap: space.xs, alignItems: "center", flexWrap: "wrap" }}>
          {actions}
          <Button onClick={copyAll} disabled={!data} style={{ borderColor: ACTION_BORDER }}>
            {copiedAll ? P.copied : `📋 ${P.copyAll}`}
          </Button>
          <Button variant="ghost" onClick={onClose}>
            {P.close}
          </Button>
        </span>
      </div>
      {error !== null && <ErrorLine error={error} />}
      {!data && error === null && <Skeleton lines={3} />}
      {data && k && (
        <>
          <div style={{ display: "flex", gap: space.xs, flexWrap: "wrap", margin: `${space.xs}px 0` }}>
            <span style={{ color: colors.muted, fontSize: font.sm, alignSelf: "center" }}>{P.common}</span>
            <CopyChip label={P.factory} value={k.factory_code} />
            <CopyChip label={P.records} value={data.record_nos.join(",")} />
            <CopyChip label={P.bl} value={(data.bl_nos ?? []).join(",")} />
            <CopyChip label={P.material} value={k.material} />
          </div>
          {data.record_nos.length > 0 && (
            <div style={{ color: colors.muted, fontSize: font.sm }}>
              {P.note(data.record_nos.join(", "), k.factory_code, k.material)}
            </div>
          )}
          {(data.record_map ?? []).map((m) => (
            <div key={m.record_no} style={{ color: colors.muted, fontSize: font.sm }}>
              {P.recordItems(m.record_no, m.items.join("·"))}
            </div>
          ))}
          {data.missing_record_rows.length > 0 && (
            <div style={{ color: colors.needCheck, fontSize: font.sm }}>
              {JUDGE.itemSheet.noRecord} {data.missing_record_rows.join(", ")}
            </div>
          )}
          <div style={{ overflowX: "auto" }}>
            <table ref={grid.ref} onKeyDown={(e) => {
                if (edit) return;
                if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "z") {
                  e.preventDefault();
                  void undo();
                  return;
                }
                grid.onKeyDown(e);
              }} aria-label={P.gridLabel} style={{ borderCollapse: "collapse", minWidth: "100%", fontSize: font.sm, userSelect: "none" /* 글자 파랑 선택 대신 칸 고르기(12/09) */ }}>
              <thead>
                <tr>
                  {data.headers.slice(0, SHOW).map((h, c) => (
                    <th
                      key={h}
                      {...grid.headProps(c)}
                      style={{ padding: "4px 8px", textAlign: "left", cursor: "pointer", background: grid.headSelected(c) ? SEL_HEAD : colors.primarySoft /* 품목사항 머리글 하늘색(엑셀·구글 시트와 같게, 12/08) */, borderRight: `1px solid ${colors.border}`, whiteSpace: "nowrap", color: EDIT_COL[c] ? colors.text : colors.muted }}
                      title={EDIT_COL[c] ? P.editable : P.computed}
                    >
                      {h}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {values.map((row, r) => (
                  <tr key={data.row_ids?.[r] ?? r}>
                    {row.map((v, c) => {
                      const props = grid.cellProps(r, c);
                      const editing = edit?.r === r && edit.c === c;
                      return (
                        <td
                          key={c}
                          {...props}
                          onDoubleClick={() => EDIT_COL[c] && setEdit({ r, c, text: v })}
                          onKeyDown={(e) => {
                            // 바로 입력하면 편집 시작(엑셀처럼)
                            if (!editing && EDIT_COL[c] && e.key.length === 1 && !e.ctrlKey && !e.metaKey && !e.altKey) {
                              e.preventDefault();
                              // 빠르게 이어 친 글자가 입력칸이 뜨기 전에 오면 이어 붙인다
                              setEdit((cur) => (cur && cur.r === r && cur.c === c ? { ...cur, text: cur.text + e.key } : { r, c, text: e.key }));
                            }
                          }}
                          style={{
                            padding: "4px 8px",
                            borderBottom: `1px solid ${colors.border}`,
                            borderRight: `1px solid ${colors.border}`, // 연한 세로선(엑셀 격자, 12/05 LSY)
                            whiteSpace: "nowrap",
                            outline: "none",
                            cursor: "cell",
                            color: EDIT_COL[c] ? colors.text : colors.muted,
                            ...grid.look(r, c),
                          }}
                        >
                          {editing ? (
                            <input
                              autoFocus
                              value={edit.text}
                              aria-label={P.editLabel(data.headers[c])}
                              onChange={(e) => setEdit({ r, c, text: e.target.value })}
                              onKeyDown={(e) => {
                                e.stopPropagation();
                                if (e.key === "Enter") {
                                  e.preventDefault();
                                  void save("down");
                                } else if (e.key === "Tab") {
                                  e.preventDefault();
                                  void save(e.shiftKey ? "left" : "right");
                                } else if (e.key === "Escape") {
                                  setEdit(null);
                                }
                              }}
                              onBlur={() => void save(null)}
                              style={{ width: "100%", minWidth: 80, font: "inherit", padding: 2 }}
                            />
                          ) : (
                            v
                          )}
                        </td>
                      );
                    })}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {(showHelp || grid.copied) && (
            <div style={{ color: colors.muted, fontSize: font.sm, marginTop: 4, display: "flex", gap: space.sm, alignItems: "center" }}>
              {showHelp && <InfoTip lines={JUDGE.info.keys} />}
              {grid.copied ? P.copied : null}
            </div>
          )}
        </>
      )}
    </section>
  );
}
