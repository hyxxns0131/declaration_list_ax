"use client";
// 신규 화주 추가 모달: 사업자 통관고유부호 + 화주명만 받는다(내부 id·가명·받는 서류는 서버가 정함, A4-1 개편 11/26).
// 화주명(2차 기업 미팅 12/08): 실제 화주명(한글·영문·숫자·공백·괄호 등)을 그대로 적는다. 등록 성공 → onCreated(id).
// 실패하면 창을 닫지 않고 입력값을 그대로 둔 채 오류를 보인다.
// 입력이 바뀌면 이전 검사 결과를 버리고 300ms 뒤 POST /settings/shippers/check 로 형식·중복을 미리 본다.
// 최종 판단은 서버 등록(POST /settings/shippers)의 재검사. 기업 설정 › 규칙 설정(ShipperList)과
// 화주 선택·관리(ShipperPicker)가 같이 쓴다. 담당: JUJ
// 12/11: 등록하면 서버가 이어서 드라이브 폴더(입력한 화주명 + 기본 폴더 4개)를 준비한다. 준비가 끝나면 바로 닫고,
// 실패·확인 필요면 '화주 등록 완료 / 드라이브 준비 실패'를 나눠 보인 뒤 [확인]으로 닫는다(다시 시도는 화주설정에서).
import { useEffect, useState, type CSSProperties } from "react";

import { Button } from "@/components/ui/Button";
import { Modal } from "@/components/ui/Modal";
import { ErrorLine, Notice } from "@/components/ui/StateBox";
import { colors, font, radius, space } from "@/components/ui/tokens";
import { ApiError } from "@/lib/api/client";
import {
  checkNewShipper,
  createShipper,
  type DriveSetupResult,
  type NewShipperCheck,
  type NewShipperField,
} from "@/lib/api/settings";
import { SETTINGS } from "@/lib/text/settings";

const N = SETTINGS.newShipper;
const DR = SETTINGS.drive;
const DEBOUNCE_MS = 300;

type CheckState =
  | { key: string; status: "checking" }
  | { key: string; status: "done"; result: NewShipperCheck }
  | { key: string; status: "error" };

type Line = { tone: "ok" | "bad" | "muted"; text: string } | null;

function lineFor(value: string, state: CheckState | null, field: NewShipperField | null, ok: string, reasons: Record<string, string>): Line {
  if (!value) return null; // 비어 있으면 안내 문구만 보이고 [추가]는 비활성
  if (!state || state.status === "checking") return { tone: "muted", text: N.checking };
  if (state.status === "error" || !field) return null; // 검사 실패는 아래 ErrorLine 없이 버튼만 막는다
  if (field.ok) return { tone: "ok", text: ok };
  return { tone: "bad", text: reasons[field.reason ?? ""] ?? field.message };
}

export function NewShipperDialog({
  onClose,
  onCreated,
}: {
  /** 예전 화주 ID 중복 검사용. 지금은 서버가 검사하므로 쓰지 않는다(ShipperPicker 호환용으로 남김). */
  existingIds?: string[];
  onClose: () => void;
  onCreated: (id: string) => void;
}) {
  const [code, setCode] = useState("");
  const [name, setName] = useState("");
  const [check, setCheck] = useState<CheckState | null>(null);
  const [nonce, setNonce] = useState(0); // 409 뒤 다시 검사
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  // 등록은 끝났지만 드라이브 준비가 끝나지 않은 경우의 결과(이때는 입력란 대신 결과만 보인다)
  const [created, setCreated] = useState<{ id: string; setup: DriveSetupResult } | null>(null);

  const codeT = code.trim();
  const nameT = name.trim();
  const key = `${codeT}|${nameT}`;

  useEffect(() => {
    if (!codeT && !nameT) {
      setCheck(null);
      return;
    }
    setCheck({ key, status: "checking" }); // 입력이 바뀌면 이전 결과는 즉시 무효
    const ctrl = new AbortController();
    const timer = window.setTimeout(() => {
      checkNewShipper(codeT, nameT, ctrl.signal)
        .then((result) => {
          if (!ctrl.signal.aborted) setCheck({ key, status: "done", result });
        })
        .catch(() => {
          if (!ctrl.signal.aborted) setCheck({ key, status: "error" });
        });
    }, DEBOUNCE_MS);
    return () => {
      window.clearTimeout(timer);
      ctrl.abort();
    };
  }, [codeT, nameT, key, nonce]);

  const state = check && check.key === key ? check : null;
  const result = state?.status === "done" ? state.result : null;
  const codeLine = lineFor(codeT, state, result?.code ?? null, N.codeOk, N.codeReasons);
  const nameLine = lineFor(nameT, state, result?.name ?? null, N.nameOk, N.nameReasons);
  const canSave = Boolean(codeT && nameT && result?.code.ok && result.name.ok && !busy);

  const create = async () => {
    if (!canSave) return;
    setBusy(true);
    setError(null);
    try {
      const out = await createShipper(codeT, nameT);
      const id = String(out.settings.shipper_id);
      const setup = out.drive_setup;
      if (setup && setup.state !== "ready" && setup.state !== "not_applicable") {
        setCreated({ id, setup }); // 등록 완료 / 드라이브 준비 실패를 나눠 보인 뒤 [확인]으로 닫는다
        setBusy(false);
        return;
      }
      onCreated(id);
    } catch (e) {
      setError(e); // 입력값은 그대로 둔다
      setBusy(false);
      if (e instanceof ApiError && e.status === 409) setNonce((n) => n + 1);
    }
  };

  const input: CSSProperties = {
    display: "block",
    width: "100%",
    boxSizing: "border-box",
    padding: `${space.xs + 4}px ${space.sm + 2}px`,
    marginTop: space.xs,
    border: `1px solid ${colors.border}`,
    borderRadius: radius,
    fontSize: font.md,
  };
  const help: CSSProperties = { display: "block", fontSize: font.sm, color: colors.muted, marginTop: space.xs };

  const field = (
    id: string,
    label: string,
    value: string,
    onChange: (v: string) => void,
    placeholder: string,
    helpText: string | null,
    line: Line,
    extra: { autoFocus?: boolean; maxLength?: number } = {},
  ) => (
    <div style={{ marginBottom: space.md }}>
      <label htmlFor={id} style={{ fontWeight: 600 }}>
        {label} <span style={{ color: colors.mismatch }}>{N.required}</span>
      </label>
      <input
        id={id}
        value={value}
        onChange={(e) => onChange(e.target.value)}
        placeholder={placeholder}
        autoComplete="off"
        spellCheck={false}
        aria-required="true"
        aria-invalid={line?.tone === "bad"}
        aria-describedby={helpText ? `${id}-help ${id}-line` : `${id}-line`}
        style={{ ...input, borderColor: line?.tone === "bad" ? colors.mismatch : colors.border }}
        {...extra}
      />
      {helpText && (
        <span id={`${id}-help`} style={help}>
          {helpText}
        </span>
      )}
      <span
        id={`${id}-line`}
        role="status"
        style={{
          display: "block",
          minHeight: 18,
          fontSize: font.sm,
          marginTop: 2,
          color: line?.tone === "ok" ? colors.ok : line?.tone === "bad" ? colors.mismatch : colors.muted,
        }}
      >
        {line && `${line.tone === "ok" ? "✓ " : line.tone === "bad" ? "■ " : ""}${line.text}`}
      </span>
    </div>
  );

  if (created) {
    const { setup } = created;
    const failed = setup.state === "failed";
    return (
      <Modal
        title={N.title}
        onClose={() => onCreated(created.id)}
        width={530}
        footer={
          <Button variant="primary" onClick={() => onCreated(created.id)}>
            {N.ok}
          </Button>
        }
      >
        <div role="status" data-testid="new-shipper-registered" style={{ color: colors.ok, fontWeight: 600 }}>
          ✓ {N.registered}
        </div>
        <div role="alert" data-testid="new-shipper-drive" style={{ color: colors.mismatch, marginTop: space.sm }}>
          {failed
            ? N.driveFailed(DR.baseReasons[setup.reason] ?? DR.baseReasonDefault)
            : N.driveCheck(setup.label)}
        </div>
        <Notice>{N.driveLater}</Notice>
      </Modal>
    );
  }

  return (
    <Modal
      title={N.title}
      onClose={onClose}
      width={530}
      footer={
        <>
          <Button onClick={onClose}>{N.cancel}</Button>
          <Button variant="primary" disabled={!canSave} onClick={create}>
            {busy ? N.creating : N.create}
          </Button>
        </>
      }
    >
      {field(
        "new-shipper-code",
        N.code,
        code,
        (v) => setCode(v.toUpperCase()),
        N.codePlaceholder,
        result?.mode === "prod" ? N.codeHelpProd : N.codeHelpDev,
        codeLine,
        { autoFocus: true, maxLength: 40 },
      )}
      {field(
        "new-shipper-name",
        N.name,
        name,
        setName, // 글자 종류는 막지 않는다(앞뒤 공백은 검사·전송 때 지움, 최종 검사는 서버)
        N.namePlaceholder,
        null,
        nameLine,
        { maxLength: 100 },
      )}
      <Notice>{N.defaultRules}</Notice>
      {error !== null && <ErrorLine error={error} />}
    </Modal>
  );
}
