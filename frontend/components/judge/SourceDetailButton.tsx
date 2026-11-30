"use client";
// 재질 근거 카드 1~3의 [자세히] → 모달로 근거 원래 값(이력·이전 수입신고서·시험성적서). 보기만. 담당: LSY (11/30)
import { useState } from "react";

import { Button } from "@/components/ui/Button";
import { Modal } from "@/components/ui/Modal";
import { ErrorLine, Skeleton } from "@/components/ui/StateBox";
import { colors, font, space } from "@/components/ui/tokens";
import { getSourceDetail } from "@/lib/api/judge";
import type { SourceDetail } from "@/lib/api/judge";
import { JUDGE } from "@/lib/text/judge";

const cell = {
  padding: 4,
  borderTop: `1px solid ${colors.border}`,
  textAlign: "left",
} as const;

export function SourceDetailButton({
  rowId,
  source,
  refId,
  title,
}: {
  rowId: string;
  source: string;
  refId: string;
  title: string;
}) {
  const [open, setOpen] = useState(false);
  const [data, setData] = useState<SourceDetail | null>(null);
  const [error, setError] = useState<unknown>(null);

  const show = () => {
    setOpen(true);
    setData(null);
    setError(null);
    getSourceDetail(rowId, source, refId).then(setData).catch(setError);
  };

  return (
    <>
      <Button small variant="ghost" onClick={show}>
        {JUDGE.detail.label.detail}
      </Button>
      {open && (
        <Modal
          title={data?.title || title}
          onClose={() => setOpen(false)}
          width={560}
        >
          {error !== null && <ErrorLine error={error} />}
          {!data && error === null && <Skeleton lines={3} />}
          {data && !data.ok && (
            <div style={{ color: colors.needCheck }}>{data.reason}</div>
          )}
          {data?.ok && (
            <div style={{ display: "grid", gap: space.sm, fontSize: font.md }}>
              <table style={{ width: "100%", borderCollapse: "collapse" }}>
                <tbody>
                  {(data.items ?? []).map((it) => (
                    <tr key={it.label}>
                      <th
                        style={{
                          ...cell,
                          color: colors.muted,
                          fontWeight: 400,
                          width: "35%",
                        }}
                      >
                        {it.label}
                      </th>
                      <td style={cell}>{it.value}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
              {data.table && data.table.rows.length > 0 && (
                <table
                  style={{
                    width: "100%",
                    borderCollapse: "collapse",
                    fontSize: font.sm,
                  }}
                >
                  <thead>
                    <tr>
                      {data.table.head.map((h) => (
                        <th key={h} style={cell}>
                          {h}
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {data.table.rows.map((r, i) => (
                      <tr key={i}>
                        {r.map((v, j) => (
                          <td key={j} style={cell}>
                            {v}
                          </td>
                        ))}
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
              <div style={{ color: colors.muted, fontSize: font.sm }}>
                {JUDGE.detail.sourceViewOnly}
              </div>
            </div>
          )}
        </Modal>
      )}
    </>
  );
}
