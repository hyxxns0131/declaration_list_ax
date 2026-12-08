"use client";
// 저장 확인 팝업(회의 결정 12/05): 변경 항목 / 이전 / 변경 후 → [취소] / [확인하고 적용]. 담당: JUJ
// 팝업을 여는 것만으로는 저장·버전 기록을 하지 않는다. 확인을 눌렀을 때 부모가 팝업에 보인 설정을 한 번만 저장한다.
// 적용 중에는 닫기·취소·다시 누르기를 막고, 실패하면 팝업을 그대로 두어 다시 시도할 수 있게 한다.
import type { ChangeRow } from "@/components/settings/changeRows";
import { Button } from "@/components/ui/Button";
import { Modal } from "@/components/ui/Modal";
import { ErrorLine } from "@/components/ui/StateBox";
import { colors, font, space } from "@/components/ui/tokens";
import { SETTINGS } from "@/lib/text/settings";

const C = SETTINGS.confirm;

export type Unconfirmed = { count: number; total: number } | "unknown" | null;

const cell = { padding: `${space.xs + 2}px ${space.sm}px`, borderBottom: `1px solid ${colors.line}`, textAlign: "left" as const };

export function SaveConfirmDialog({
  shipperName,
  rows,
  card = false,
  unconfirmed,
  saving,
  error,
  onCancel,
  onConfirm,
}: {
  shipperName: string;
  rows: ChangeRow[];
  /** 맨 위가 '화주 특이사항' 카드인 화주(color_skip_on_top, A사)면 메모 저장 제목도 '화주 특징' */
  card?: boolean;
  unconfirmed: Unconfirmed;
  saving: boolean;
  error: unknown;
  onCancel: () => void;
  onConfirm: () => void;
}) {
  // 화주별 특이사항(메모)만 바꿨으면 규칙 적용·버전 기록 문구 대신 메모 저장 문구(12/07)
  const notesOnly = rows.length > 0 && rows.every((r) => r.key === "shipper_notes");
  const title = notesOnly ? (card ? C.notesTitleCard : C.notesTitle) : C.title;
  const close = () => {
    if (!saving) onCancel(); // 적용 중에는 닫지 않는다(결과를 기다림)
  };
  return (
    <Modal
      title={title}
      onClose={close}
      width={620}
      footer={
        <>
          <Button onClick={close} disabled={saving}>
            {C.cancel}
          </Button>
          <Button variant="primary" onClick={onConfirm} disabled={saving} aria-busy={saving}>
            {saving ? C.saving : error !== null ? C.retry : C.ok}
          </Button>
        </>
      }
    >
      <p style={{ marginTop: 0 }}>
        <span style={{ color: colors.muted }}>{C.shipper}</span> <strong>{shipperName}</strong>
      </p>
      {rows.length === 0 ? (
        <p style={{ color: colors.muted }}>{C.noRuleChange}</p>
      ) : (
        <table style={{ width: "100%", borderCollapse: "collapse", fontSize: font.md }} aria-label={title}>
          <thead>
            <tr style={{ background: colors.bgSubtle }}>
              <th style={cell}>{C.colItem}</th>
              <th style={cell}>{C.colBefore}</th>
              <th style={cell}>{C.colAfter}</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.key}>
                <td style={{ ...cell, fontWeight: 600 }}>{r.label}</td>
                <td style={{ ...cell, color: colors.muted }}>{r.before}</td>
                <td style={cell}>{r.after}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {unconfirmed && !notesOnly && (
        <p role="note" style={{ margin: `${space.md}px 0 0`, color: colors.needCheck, fontSize: font.sm }}>
          ⚠ {unconfirmed === "unknown" ? C.unconfirmedUnknown : C.unconfirmed(unconfirmed.count, unconfirmed.total)}
        </p>
      )}
      <p style={{ margin: `${space.md}px 0 0`, fontSize: font.sm }}>{notesOnly ? C.notesApplyNote : C.applyNote}</p>
      <p style={{ margin: `${space.xs}px 0 0`, fontSize: font.sm, color: colors.muted }}>{C.cancelNote}</p>
      {error !== null && (
        <div style={{ marginTop: space.sm }}>
          <p style={{ margin: 0, color: colors.mismatch, fontSize: font.sm }}>{C.failed}</p>
          <ErrorLine error={error} />
        </div>
      )}
    </Modal>
  );
}
