"use client";
// 모델별 수입신고서 전부 + 연결된 실적번호 (규칙 확인용, google-test 전용 12/04). 실적을 만들지 않는 보기 전용 표.
import { useEffect, useState } from "react";

import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { SectionTitle } from "@/components/ui/Card";
import { ErrorLine, Skeleton } from "@/components/ui/StateBox";
import { colors, space } from "@/components/ui/tokens";
import {
  confirmModelRecord,
  getOverview,
  undoModelRecord,
  type DeclRow,
} from "@/lib/api/registry";

const cell = {
  padding: `${space.xs}px ${space.sm}px`,
  borderBottom: `1px solid ${colors.border}`,
  fontSize: 13,
};

export function DeclOverview({
  shipperId,
  reloadKey,
}: {
  shipperId: string;
  reloadKey: number;
}) {
  const [rows, setRows] = useState<DeclRow[] | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [onlyCheck, setOnlyCheck] = useState(false);
  // 접기·펼치기(12/04): 기본 접힘. 확인 필요가 있으면 제목에 숫자만 보임
  const [open, setOpen] = useState(false);

  useEffect(() => {
    if (!shipperId) return;
    setRows(null);
    setError(null);
    getOverview(shipperId).then(setRows).catch(setError);
  }, [shipperId, reloadKey]);

  const [msg, setMsg] = useState("");
  const [typed, setTyped] = useState<Record<string, string>>({});
  const reload = () => getOverview(shipperId).then(setRows).catch(setError);
  // 담당자 확정: 모델 ↔ 실적번호 (12/04). 추측을 그대로 쓰거나 직접 적은 번호
  const confirm = (model: string, no: string) => {
    const recordNo = no.replace(/\D/g, "").slice(0, 12);
    if (recordNo.length !== 12) {
      setMsg("실적번호 12자리를 적어 주세요");
      return;
    }
    confirmModelRecord(shipperId, model, recordNo)
      .then(() => {
        setMsg(`${model} → 실적 ${recordNo} 확정`);
        reload();
      })
      .catch((e: unknown) =>
        setMsg(
          `확정하지 못함: ${e instanceof Error ? e.message : "서버 오류"}`,
        ),
      );
  };
  const undo = (model: string, no: string) =>
    undoModelRecord(shipperId, model, no)
      .then(() => {
        setMsg(
          `${model} ↔ 실적 ${no} 담당자 확정 취소(폴더·유니패스로 연결된 것은 그대로)`,
        );
        reload();
      })
      .catch(() => setMsg("취소하지 못함: 서버 오류"));

  const shown = (rows ?? []).filter(
    (r) => !onlyCheck || r.status === "확인 필요",
  );
  const need = (rows ?? []).filter((r) => r.status === "확인 필요").length;

  return (
    <div style={{ marginTop: space.lg }}>
      <SectionTitle
        actions={
          <label style={{ fontSize: 13 }}>
            <input
              type="checkbox"
              checked={onlyCheck}
              onChange={(e) => setOnlyCheck(e.target.checked)}
            />{" "}
            확인 필요만
          </label>
        }
      >
        <button
          type="button"
          onClick={() => setOpen((v) => !v)}
          aria-expanded={open}
          style={{
            border: "none",
            background: "none",
            padding: 0,
            cursor: "pointer",
            font: "inherit",
            color: "inherit",
          }}
        >
          {open ? "▾" : "▸"} 모델별 수입신고서 (모델당 최신 1줄 · 규칙 확인용 ·
          확인 필요 {need}건)
        </button>
      </SectionTitle>
      {open && (
        <>
          {msg && (
            <p style={{ margin: `0 0 ${space.sm}px`, fontSize: 13 }}>{msg}</p>
          )}
          {error !== null && <ErrorLine error={error} />}
          {rows === null && error === null && <Skeleton lines={3} />}
          {rows && (
            <div style={{ overflowX: "auto" }}>
              <table style={{ borderCollapse: "collapse", width: "100%" }}>
                <thead>
                  <tr>
                    {[
                      "모델",
                      "접수번호",
                      "접수일",
                      "처리일",
                      "검사",
                      "제조업소 코드",
                      "재질",
                      "연결된 실적번호",
                      "규칙 추측(확인 필요)",
                      "상태",
                    ].map((h) => (
                      <th
                        key={h}
                        style={{
                          ...cell,
                          textAlign: "left",
                          color: colors.muted,
                        }}
                      >
                        {h}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {shown.map((r) => (
                    <tr key={`${r.model}-${r.receipt_no}`}>
                      <td style={cell} title={r.model}>{r.label || r.model || "-"}</td>
                      <td style={cell}>
                        {r.receipt_no}
                        {(r.other_receipts ?? []).length > 0 && (
                          <div
                            style={{ color: colors.muted, fontSize: 12 }}
                            title={(r.other_receipts ?? []).join("\n")}
                          >
                            외 {(r.other_receipts ?? []).length}건:{" "}
                            {(r.other_receipts ?? []).join(", ")}
                          </div>
                        )}
                      </td>
                      <td style={cell}>{r.receipt_date}</td>
                      <td style={cell}>{r.accepted_date}</td>
                      <td style={cell}>{r.inspection_type}</td>
                      <td style={cell}>{r.maker_code}</td>
                      <td style={cell}>{r.materials.join(", ")}</td>
                      <td style={cell}>
                        {r.record_nos.map((no) => (
                          <div key={no}>
                            {no}{" "}
                            <button
                              type="button"
                              title="담당자 확정 취소(담당자가 확정한 연결만 지움)"
                              onClick={() => undo(r.model, no)}
                              style={{
                                border: "none",
                                background: "none",
                                color: colors.muted,
                                cursor: "pointer",
                              }}
                            >
                              ×
                            </button>
                          </div>
                        ))}
                      </td>
                      <td style={cell} title={r.guess_note || ""}>
                        {r.guess
                          ? `${r.guess} (추측)`
                          : r.status === "확인 필요"
                            ? r.guess_note || "후보 없음"
                            : "—"}
                        {r.status === "확인 필요" &&
                          !r.model.startsWith("(모델 없음)") && (
                            <div
                              style={{
                                display: "flex",
                                gap: space.xs,
                                marginTop: space.xs,
                              }}
                            >
                              {r.guess && (
                                <Button
                                  small
                                  onClick={() =>
                                    confirm(r.model, r.guess ?? "")
                                  }
                                >
                                  추측대로 확정
                                </Button>
                              )}
                              <input
                                value={typed[r.model] ?? ""}
                                onChange={(e) =>
                                  setTyped((t) => ({
                                    ...t,
                                    [r.model]: e.target.value,
                                  }))
                                }
                                placeholder="실적번호 12자리"
                                aria-label={`${r.model} 실적번호 직접 입력`}
                                style={{ width: 120, fontSize: 12 }}
                              />
                              <Button
                                small
                                onClick={() =>
                                  confirm(r.model, typed[r.model] ?? "")
                                }
                              >
                                확정
                              </Button>
                            </div>
                          )}
                      </td>
                      <td style={cell}>
                        <Badge
                          tone={r.status === "확인 필요" ? "needCheck" : "ok"}
                        >
                          {r.status}
                        </Badge>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </>
      )}
    </div>
  );
}
