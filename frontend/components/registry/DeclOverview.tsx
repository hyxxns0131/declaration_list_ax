"use client";
// 모델별 수입신고서 전부 + 연결된 실적번호 (규칙 확인용, google-test 전용 12/04). 실적을 만들지 않는 보기 전용 표.
import { useEffect, useState } from "react";

import { Badge } from "@/components/ui/Badge";
import { SectionTitle } from "@/components/ui/Card";
import { ErrorLine, Skeleton } from "@/components/ui/StateBox";
import { colors, space } from "@/components/ui/tokens";
import { getOverview, type DeclRow } from "@/lib/api/registry";

const cell = { padding: `${space.xs}px ${space.sm}px`, borderBottom: `1px solid ${colors.border}`, fontSize: 13 };

export function DeclOverview({ shipperId, reloadKey }: { shipperId: string; reloadKey: number }) {
  const [rows, setRows] = useState<DeclRow[] | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [onlyCheck, setOnlyCheck] = useState(false);

  useEffect(() => {
    if (!shipperId) return;
    setRows(null);
    setError(null);
    getOverview(shipperId).then(setRows).catch(setError);
  }, [shipperId, reloadKey]);

  const shown = (rows ?? []).filter((r) => !onlyCheck || r.status === "확인 필요");
  const need = (rows ?? []).filter((r) => r.status === "확인 필요").length;

  return (
    <div style={{ marginTop: space.lg }}>
      <SectionTitle
        actions={
          <label style={{ fontSize: 13 }}>
            <input type="checkbox" checked={onlyCheck} onChange={(e) => setOnlyCheck(e.target.checked)} /> 확인 필요만
          </label>
        }
      >
        모델별 수입신고서 (모델당 최신 1줄 · 규칙 확인용 · 확인 필요 {need}건)
      </SectionTitle>
      {error !== null && <ErrorLine error={error} />}
      {rows === null && error === null && <Skeleton lines={3} />}
      {rows && (
        <div style={{ overflowX: "auto" }}>
          <table style={{ borderCollapse: "collapse", width: "100%" }}>
            <thead>
              <tr>
                {["모델", "접수번호", "접수일", "처리일", "검사", "제조업소 코드", "재질", "연결된 실적번호", "규칙 추측(확인 필요)", "상태"].map((h) => (
                  <th key={h} style={{ ...cell, textAlign: "left", color: colors.muted }}>
                    {h}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {shown.map((r) => (
                <tr key={`${r.model}-${r.receipt_no}`}>
                  <td style={cell}>{r.model || "-"}</td>
                  <td style={cell}>
                    {r.receipt_no}
                    {(r.other_receipts ?? []).length > 0 && (
                      <div style={{ color: colors.muted, fontSize: 12 }} title={(r.other_receipts ?? []).join("\n")}>
                        외 {(r.other_receipts ?? []).length}건: {(r.other_receipts ?? []).join(", ")}
                      </div>
                    )}
                  </td>
                  <td style={cell}>{r.receipt_date}</td>
                  <td style={cell}>{r.accepted_date}</td>
                  <td style={cell}>{r.inspection_type}</td>
                  <td style={cell}>{r.maker_code}</td>
                  <td style={cell}>{r.materials.join(", ")}</td>
                  <td style={cell}>{r.record_nos.join(", ")}</td>
                  <td style={cell} title={r.guess_note || ""}>
                    {r.guess ? `${r.guess} (추측)` : r.status === "확인 필요" ? (r.guess_note || "후보 없음") : "—"}
                  </td>
                  <td style={cell}>
                    <Badge tone={r.status === "확인 필요" ? "needCheck" : "ok"}>{r.status}</Badge>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
