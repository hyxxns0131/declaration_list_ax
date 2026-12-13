"use client";
// 서류 칸 팝업(12/13 LSY): 전체 등록 사항 표에서 서류로 채운 칸을 누르면
// 인보이스·패킹리스트·B/L·원산지증명서·유니패스에서 각각 무엇으로 읽혔는지 나란히 보여 준다.
// 데이터는 KHS 검수 API(getReview의 sections)를 읽기만 한다. 값 고르기는 서류 대조 서랍(ReviewDrawer)으로 넘긴다. 담당: LSY
import { useEffect, useState } from "react";

import { Button } from "@/components/ui/Button";
import { Modal } from "@/components/ui/Modal";
import { ErrorLine, Skeleton } from "@/components/ui/StateBox";
import { colors, font, space } from "@/components/ui/tokens";
import { getReview } from "@/lib/api/history";
import { DOC_VALUES as D } from "@/lib/text/judge";
import { PANEL } from "@/lib/text/review";
import type { CellValue, HistoryRow, PanelCol, ReviewSection } from "@/lib/types/history";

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

/** 이 열이 서류에서 오는 칸인지(팝업을 붙일지) */
export const hasDocValues = (column: string) => column in PANEL_LABEL;

const COLS: PanelCol[] = ["CI", "PL", "BL", "CO", "UNIPASS"];
type Line = ReviewSection["rows"][number];

const text = (v: CellValue | undefined) =>
  v === null || v === undefined || v === "" ? D.empty : String(v);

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
}: {
  row: HistoryRow;
  column: string;
  onClose: () => void;
  onOpenDrawer: (rowId: string) => void;
}) {
  const [lines, setLines] = useState<Line[] | null>(null);
  const [error, setError] = useState<unknown>(null);

  useEffect(() => {
    let alive = true;
    const match = PANEL_LABEL[column];
    getReview(row.row_id)
      .then((r) => {
        if (!alive) return;
        const all = (r.sections ?? []).flatMap((s) => s.rows);
        setLines(match ? all.filter((x) => match(x.label)) : []);
      })
      .catch((e) => alive && setError(e));
    return () => {
      alive = false;
    };
  }, [row.row_id, column]);

  const name = row.model || "";

  return (
    <Modal
      title={D.title(column.split(" (")[0], name)}
      onClose={onClose}
      width={380}
      footer={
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
      }
    >
      {error ? (
        <ErrorLine error={error} />
      ) : !lines ? (
        <Skeleton />
      ) : lines.length === 0 ? (
        <div style={{ color: colors.muted, fontSize: font.sm }}>{D.none}</div>
      ) : (
        <div style={{ display: "grid", gap: space.sm }}>
          {lines.map((l, i) => {
            const docs = COLS.filter((c) => text(l.values[c]) !== D.empty);
            return (
              <div key={`${l.label}-${l.item ?? i}`}>
                {lines.length > 1 && (
                  <div style={{ fontSize: font.sm, color: colors.muted }}>{l.item ? D.item(l.item) : l.label}</div>
                )}
                {docs.length === 0 ? (
                  <div style={{ fontSize: font.sm, color: colors.muted }}>{D.none}</div>
                ) : (
                  docs.map((c) => (
                    <div key={c} style={{ display: "flex", justifyContent: "space-between", gap: space.sm, fontSize: font.md }}>
                      <span style={{ color: colors.muted }}>{PANEL.cols[c]}</span>
                      <span style={{ fontWeight: 600 }}>{text(l.values[c])}</span>
                    </div>
                  ))
                )}
                <div style={{ fontSize: font.sm, color: STATE_COLOR[l.status] ?? colors.muted, marginTop: 2 }}>
                  {l.status}
                  {l.final?.why ? ` · ${l.final.why}` : ""}
                </div>
              </div>
            );
          })}
        </div>
      )}
    </Modal>
  );
}
