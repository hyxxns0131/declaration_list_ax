"use client";
// 재질 근거 카드 1~3: 근거 글자를 누르면 모달로 원래 값(이력·이전 수입신고서·시험성적서). 보기만. 담당: LSY (11/30)
// 12/01 버튼 줄이기: [자세히] 버튼 대신 근거 글자 자체가 눌린다(밑줄 점선).
import { useState } from "react";
import type { ReactNode } from "react";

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

export const linkText = {
  background: "none",
  border: "none",
  padding: 0,
  font: "inherit",
  color: "inherit",
  textAlign: "left",
  cursor: "pointer",
  textDecoration: "underline dotted",
  textUnderlineOffset: 3,
} as const;

export function SourceDetailButton({
  rowId,
  source,
  refId,
  title,
  children,
}: {
  rowId: string;
  source: string;
  refId: string;
  title: string;
  children: ReactNode;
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
      <button type="button" onClick={show} style={linkText} title={JUDGE.detail.sourceOpen}>
        {children}
      </button>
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
