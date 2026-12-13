"use client";
// 서류 칸 팝업(12/13 LSY): 전체 등록 사항 표에서 서류로 채운 칸을 누르면
// 인보이스·패킹리스트·B/L·원산지증명서·유니패스에서 각각 무엇으로 읽혔는지 나란히 보여 준다.
// 서류 값 하나를 눌러 쓰거나 직접 입력해 저장(final_value, 근거 MANUAL). 날짜 칸은 날짜 입력(12/13 LSY).
// 데이터는 KHS 검수 API(getReview sections)·저장 API(resolveRow·patchCell)를 부르기만 한다. 담당: LSY
import { useEffect, useState } from "react";

import { Button } from "@/components/ui/Button";
import { Modal } from "@/components/ui/Modal";
import { ErrorLine, Skeleton } from "@/components/ui/StateBox";
import { colors, font, space } from "@/components/ui/tokens";
import { getReview, patchCell, resolveRow } from "@/lib/api/history";
import { fmtCell, shown } from "@/lib/format";
import { DOC_VALUES as D } from "@/lib/text/judge";
import { PANEL } from "@/lib/text/review";
import type { CellValue, HistoryRow, PanelCol, PickKey, ReviewSection } from "@/lib/types/history";

/** 검역이력 열 이름 → 검수 패널 줄 이름(백엔드 a1_history/review/panel.py LIST_COL과 같게) */
const PANEL_LABEL: Record<string, (label: string) => boolean> = {
  "B/L Number": (l) => l === "B/L 번호",
  선적일: (l) => l === "선적일(B/L)",
  모선명: (l) => l === "모선",
  "선적항 코드": (l) => l === "선적항",
  "도착항 코드": (l) => l === "도착항",
  입항일: (l) => l === "입항일",
  반입일: (l) => l === "반입일",
  "CI 통화": (l) => l === "통화",
  모델: (l) => l === "모델",
  "영문 제품명": (l) => l === "품명",
  입수: (l) => l === "입수(전체 개수)",
  "카톤 수": (l) => l === "카톤 수",
  순중량: (l) => l === "순중량(kg)",
  "가격(수출국)": (l) => l.startsWith("금액"),
};

/** 계산 칸(직접 입력 금지, AGENTS 5-5 가격(USD) 등)은 팝업을 열지 않는다 */
const COMPUTED = new Set(["가격(USD)", "USD 환율", "CI 통화 환율"]);
const DATE_COLS = new Set(["선적일", "입항일", "반입일", "검역 신고일자"]);

/** 팝업을 붙일 칸: 서류 칸 + 그 밖의 직접 입력 칸(계산 칸 제외) */
export const hasDocValues = (column: string) => !COMPUTED.has(column);

const COLS: PanelCol[] = ["CI", "PL", "BL", "CO", "UNIPASS"];
type Line = ReviewSection["rows"][number];

const text = (v: CellValue | undefined) =>
  v === null || v === undefined || v === "" ? D.empty : String(v);

/** 날짜 값 → input[type=date] 값(YYYY-MM-DD) */
const toIso = (v: CellValue | undefined) => {
  const m = /^(\d{4})[-./]?(\d{1,2})[-./]?(\d{1,2})/.exec(String(v ?? ""));
  return m ? `${m[1]}-${m[2].padStart(2, "0")}-${m[3].padStart(2, "0")}` : "";
};

const STATE_COLOR: Record<string, string> = {
  다름: colors.mismatch,
  일치: colors.ok,
  해결됨: colors.ok,
};

export function DocValuesPopup({
  row,
  column,
  onClose,
  onOpenDrawer,
  onChanged,
}: {
  row: HistoryRow;
  column: string;
  onClose: () => void;
  onOpenDrawer: (rowId: string) => void;
  onChanged: () => void;
}) {
  const isDate = DATE_COLS.has(column);
  const cell = row.cells[column];
  const current = shown(cell);
  const [lines, setLines] = useState<Line[] | null>(PANEL_LABEL[column] ? null : []);
  const [error, setError] = useState<unknown>(null);
  const [draft, setDraft] = useState(isDate ? toIso(current) : current == null ? "" : String(current));
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    const match = PANEL_LABEL[column];
    if (!match) return;
    let alive = true;
    getReview(row.row_id)
      .then((r) => {
        if (!alive) return;
        const all = (r.sections ?? []).flatMap((s) => s.rows);
        setLines(all.filter((x) => match(x.label)));
      })
      .catch((e) => alive && setError(e));
    return () => {
      alive = false;
    };
  }, [row.row_id, column]);

  const run = async (fn: () => Promise<unknown>) => {
    setBusy(true);
    setError(null);
    try {
      await fn();
      onChanged();
      onClose();
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  };
  // 대조 항목(item)이 하나면 KHS resolve(근거 'MANUAL: ○○ 값 선택'), 아니면 칸 직접 수정
  const item = lines && lines.length === 1 ? lines[0].item : null;
  const pick = (src: PickKey, value: CellValue) =>
    run(() => (item ? resolveRow(row.row_id, [{ item, source: src, value }]) : patchCell(row.row_id, { column, value })));
  const save = () => {
    const v = draft.trim();
    // 서류 값과 다르면 한 번 묻는다(12/13): 잘못 고친 것을 저장 전에 알아차리게
    const docVals = (lines ?? []).flatMap((l) => COLS.map((c) => l.values[c])).filter((x) => text(x) !== D.empty).map(String);
    const norm = (x: string) => x.replace(/[,\s]/g, "").replace(/[-./]/g, "");
    if (v && docVals.length && !docVals.some((d) => norm(d) === norm(v)) && !window.confirm(D.confirmDiff(v, [...new Set(docVals)].join(", ")))) return;
    return run(() => (item ? resolveRow(row.row_id, [{ item, source: "manual", value: v }]) : patchCell(row.row_id, { column, value: v })));
  };
  const name = row.model || "";
  const edited = cell?.final_value !== null && cell?.final_value !== undefined;

  return (
    <Modal
      title={D.title(column.split(" (")[0], name)}
      onClose={onClose}
      width={380}
      footer={
        PANEL_LABEL[column] ? (
          <Button
            small
            variant="ghost"
            onClick={() => {
              onOpenDrawer(row.row_id);
              onClose();
            }}
          >
            {D.drawer}
          </Button>
        ) : undefined
      }
    >
      {error !== null && <ErrorLine error={error} />}
      {!lines ? (
        <Skeleton />
      ) : (
        <div style={{ display: "grid", gap: space.sm }}>
          {lines.map((l, i) => {
            const docs = COLS.filter((c) => text(l.values[c]) !== D.empty);
            return (
              <div key={`${l.label}-${l.item ?? i}`}>
                {lines.length > 1 && (
                  <div style={{ fontSize: font.sm, color: colors.muted }}>{l.item ? D.item(l.item) : l.label}</div>
                )}
                {docs.map((c) => (
                  <div key={c} style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: space.sm, fontSize: font.md }}>
                    <span style={{ color: colors.muted }}>{PANEL.cols[c]}</span>
                    <span style={{ display: "inline-flex", gap: space.xs, alignItems: "center" }}>
                      <span style={{ fontWeight: 600 }}>{text(l.values[c])}</span>
                      {lines.length === 1 && (
                        <Button small variant="ghost" disabled={busy} onClick={() => void pick(c as PickKey, l.values[c])}>
                          {D.use}
                        </Button>
                      )}
                    </span>
                  </div>
                ))}
                <div style={{ fontSize: font.sm, color: STATE_COLOR[l.status] ?? colors.muted, marginTop: 2 }}>
                  {l.status}
                  {l.final?.why ? ` · ${l.final.why}` : ""}
                </div>
              </div>
            );
          })}
          <div style={{ borderTop: lines.length ? `1px solid ${colors.border}` : undefined, paddingTop: lines.length ? space.sm : 0 }}>
            <label style={{ fontSize: font.sm, color: colors.muted }}>
              {D.manual}
              {current != null && current !== "" ? ` (${D.now}: ${fmtCell(column, current)})` : ""}
            </label>
            <div style={{ display: "flex", gap: space.xs, marginTop: 2 }}>
              <input
                type={isDate ? "date" : "text"}
                value={draft}
                onChange={(e) => setDraft(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter" && !busy) void save();
                }}
                style={{ flex: 1, padding: space.xs, fontSize: font.md }}
              />
              <Button small disabled={busy} onClick={() => void save()}>
                {D.save}
              </Button>
            </div>
            {edited && (
              <Button small variant="ghost" disabled={busy} onClick={() => void run(() => patchCell(row.row_id, { column, clear: true }))}>
                {D.revert}
              </Button>
            )}
          </div>
        </div>
      )}
    </Modal>
  );
}
