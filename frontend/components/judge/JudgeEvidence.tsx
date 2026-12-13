"use client";
// 판단 근거 팝오버 (DESIGN 5장): 근거 목록 + 다른 후보(만료 실적은 취소선), 고르면 PATCH. 담당: LSY
// 근거 확인 + 후보 고르기 + 직접 입력(12/03 다시 살림, 판단·수정 화면)
import { useEffect, useState } from "react";

import ProductLink from "@/components/judge/ProductLink";

import {
  FactoryCard,
  FactoryCases,
  MaterialCards,
  RecordCard,
  SourceReview,
} from "@/components/judge/JudgeDetailPanel";
import { LabelReadBox } from "@/components/judge/LabelReadBox";
import { REPORT_GAP, ReportGapBox } from "@/components/judge/ReportGapBox";
import { cellLevel, useRequiredColumns } from "@/components/judge/cellLevel";
import { Button } from "@/components/ui/Button";
import { Modal } from "@/components/ui/Modal";
import { ErrorLine, Skeleton } from "@/components/ui/StateBox";
import { colors, font, space } from "@/components/ui/tokens";
import { fmtDate, shown } from "@/lib/format";
import { patchCell } from "@/lib/api/history";
import { getJudge } from "@/lib/api/judge";
import { JUDGE } from "@/lib/text/judge";
import type { HistoryRow } from "@/lib/types/history";
import type { JudgeDetail } from "@/lib/types/judge";

export const JUDGE_COLUMNS = {
  material: "재질 (재질 코드명으로 작성, 가나다 순으로 기재)",
  maker: "제조사",
  record: "실적접수번호 (승인일)",
  spec: "재질 구분 (깊이·용량·용도)", // 12/08 LSY: 성적서 후보를 근거 창에서 고르기
} as const;

type Kind = keyof typeof JUDGE_COLUMNS;
/** 색상 칸(12/09 LSY): 표 칸 목록(JUDGE_COLUMNS)에는 넣지 않고 이 창에서만 — 근거 + 직접 입력·저장·되돌리기 */
export const COLOR_EVIDENCE_COLUMN = "색상";
type ViewKind = Kind | "color";

export function kindOf(column: string): Kind | null {
  const hit = (Object.keys(JUDGE_COLUMNS) as Kind[]).find(
    (k) => JUDGE_COLUMNS[k] === column,
  );
  return hit ?? null;
}

interface Option {
  value: string;
  label: string;
  note?: string;
  strike?: boolean;
  disabled?: boolean;
}

/** 재질 구분 후보: 칸 근거의 '성적서 후보: <검체> <구분>'을 구분별로 묶는다(12/08 LSY). */
const SPEC_CAND = "성적서 후보: ";
const SPEC_COND = /(깊이|용량)\s[\d.]+\s?\S+\s(이상|미만|이하|초과)$/;
function specOptions(row: HistoryRow): Option[] {
  const by = new Map<string, string[]>();
  for (const e of row.cells[JUDGE_COLUMNS.spec]?.evidence ?? []) {
    if (!e.note.startsWith(SPEC_CAND)) continue;
    const text = e.note.slice(SPEC_CAND.length).trim();
    const m = text.match(SPEC_COND);
    if (!m) continue;
    const part = text.slice(0, m.index).trim();
    const list = by.get(m[0]) ?? [];
    if (part && !list.includes(part)) list.push(part);
    by.set(m[0], list);
  }
  return [...by].map(([value, parts]) => ({
    value,
    label: value,
    note: JUDGE.evidence.specParts(parts),
  }));
}

/** 색상 후보: 칸 근거의 '색 후보: <색> (검체 …)' — 실적 성적서 검체 색 전부(12/09 LSY) */
const COLOR_CAND = "색 후보: ";
function colorOptions(row: HistoryRow): Option[] {
  const out: Option[] = [];
  for (const e of row.cells[COLOR_EVIDENCE_COLUMN]?.evidence ?? []) {
    if (!e.note.startsWith(COLOR_CAND)) continue;
    const rest = e.note.slice(COLOR_CAND.length);
    const m = rest.match(/^(.*?)\s\((검체 .*)\)$/);
    // 한 검체 색 칸에 여러 색('A/B/C, A/B, A')이면 보기에서만 색마다 나누고, 같은 색은 한 줄로 합친다(12/09 LSY)
    const note = [m?.[2], e.ref && `실적 ${e.ref}`].filter(Boolean).join(" · ");
    // 세트 묶음('A/B/C')도 한 후보로 둔다 — 세트 제품은 묶음 그대로가 맞을 수 있음
    const raw = (m ? m[1] : rest).split(",").map((v) => v.trim()).filter(Boolean);
    const vals = [...raw.filter((v) => v.includes("/")), ...raw.flatMap((v) => v.split("/")).map((v) => v.trim())];
    for (const value of vals.filter(Boolean)) {
      const hit = out.find((o) => o.value.toUpperCase() === value.toUpperCase());
      if (!hit) out.push({ value, label: value, note });
      else if (m?.[2] && !hit.note?.includes(m[2])) hit.note = `${hit.note} / ${m[2]}`;
    }
  }
  return out;
}

function options(kind: ViewKind, d: JudgeDetail, row: HistoryRow): Option[] {
  if (kind === "color") return colorOptions(row);
  if (kind === "spec") return specOptions(row);
  if (kind === "material")
    return (d.material?.candidates ?? []).map((v) => ({ value: v, label: v }));
  if (kind === "maker") {
    const name = String(shown(row.cells[JUDGE_COLUMNS.maker]) ?? "").replace(
      /\s*\([^)]*\)\s*$/,
      "",
    );
    return (d.maker?.candidates ?? []).map((c) => ({
      value: `${name || c.name || ""} (${c.code})`.trim(),
      label: `${c.code}: ${c.address}`,
      note:
        typeof c.score === "number"
          ? JUDGE.evidence.score(c.score, d.maker?.rule?.min_score)
          : c.status,
    }));
  }
  return (d.record?.candidates ?? []).map((c) => ({
    value: c.value,
    label: `${c.value} · ${c.materials.join(", ")}`,
    note: c.expired
      ? `${JUDGE.evidence.expired} ${fmtDate(c.expires_on)}`
      : c.fits
        ? `~${fmtDate(c.expires_on)}`
        : c.reason || JUDGE.evidence.notFit,
    strike: c.expired,
    disabled: c.expired,
  }));
}

const DIRECT = "__direct__";

export function JudgeEvidence({
  row,
  column,
  onClose,
  onChanged,
}: {
  row: HistoryRow;
  column: string;
  onClose: () => void;
  onChanged: () => void;
}) {
  const kind: ViewKind = column === COLOR_EVIDENCE_COLUMN ? "color" : (kindOf(column) ?? "material");
  const [detail, setDetail] = useState<JudgeDetail | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [choice, setChoice] = useState<string>("");
  const [direct, setDirect] = useState("");
  const [busy, setBusy] = useState(false);
  const [page, setPage] = useState<"main" | "label">("main"); // 라벨 읽기 = 창 안 다음 쪽(12/03)
  const reload = () => getJudge(row.row_id).then(setDetail).catch(setError);
  const cell = row.cells[column];
  const req = useRequiredColumns();
  const current = String(shown(cell) ?? "");

  useEffect(() => {
    getJudge(row.row_id).then(setDetail).catch(setError);
  }, [row.row_id]);

  useEffect(() => setChoice(current), [current]);

  // 12/08 LSY: 프로그램 값이 맞으면 같은 값을 골라 '확인' → 확정 값으로 저장해 더 이상 문제 칸이 아니게
  // 노란 칸만(빨강은 자료를 채우거나 다른 값을 골라야 꺼짐)
  const confirmOnly = !!current.trim() && cell?.final_value == null && cellLevel(row, column, req) === "yellow";
  const apply = async () => {
    const value = choice === DIRECT ? direct.trim() : choice;
    if (!value || (value === current && !confirmOnly)) return;
    setBusy(true);
    try {
      await patchCell(row.row_id, { column, value });
      onChanged();
      onClose();
    } catch (e) {
      setError(e);
      setBusy(false);
    }
  };

  // 확정 값 취소(12/09 LSY): 잘못 확인·결정했을 때 프로그램 값으로 돌아감(검역이력 Delete와 같음)
  const undoFinal = async () => {
    if (!window.confirm(JUDGE.evidence.undoConfirm)) return;
    setBusy(true);
    try {
      await patchCell(row.row_id, { column, clear: true });
      onChanged();
      onClose();
    } catch (e) {
      setError(e);
      setBusy(false);
    }
  };

  const name = String(shown(row.cells["한글 제품명(모델넘버)"]) ?? row.model);
  const opts = detail ? options(kind, detail, row) : [];
  // 재질 구분: 성적서 후보 줄은 아래 '후보'에 구분별로 묶여 보이므로 근거 목록에서는 뺀다(12/08 LSY: 너무 길다)
  const evidence = (cell?.evidence ?? []).filter(
    (e) =>
      (kind !== "spec" || !e.note.startsWith(SPEC_CAND)) &&
      (kind !== "color" || !e.note.startsWith(COLOR_CAND)),
  );

  return (
    <Modal
      title={JUDGE.evidence.title(column.split(" (")[0], name)}
      onClose={onClose}
      width={980}
      footer={
        <>
          <Button onClick={onClose}>닫기</Button>
          {cell?.final_value != null && row.status !== "승인" && (
            <Button disabled={busy} onClick={undoFinal} title={JUDGE.evidence.undoHint}>
              {JUDGE.evidence.undo}
            </Button>
          )}
          <Button
            variant="primary"
            disabled={
              busy ||
              row.status === "승인" ||
              !choice ||
              (choice === current && !confirmOnly) ||
              (choice === DIRECT && !direct.trim())
            }
            onClick={apply}
          >
            {choice === current && confirmOnly ? JUDGE.evidence.confirm : JUDGE.evidence.apply}
          </Button>
        </>
      }
    >
      {page === "label" ? (
        <div style={{ display: "grid", gap: space.sm }}>
          <div>
            <Button small onClick={() => setPage("main")}>
              {JUDGE.detail.label.back}
            </Button>
          </div>
          <LabelReadBox
            rowId={row.row_id}
            model={row.model}
            shipperId={row.shipper_id}
            autoRead
            onChanged={() => {
              void reload();
              onChanged();
            }}
          />
        </div>
      ) : (
        <>
          {/* 근거: 칸 종류에 맞는 판단 근거 카드(12/03 회의 — 재질 4장·제조업소·정밀검사 실적) */}
          {detail && kind === "material" && (
            <MaterialCards
              detail={detail}
              rowId={row.row_id}
              model={row.model}
              shipperId={row.shipper_id}
              onChanged={() => void reload()}
              onOpenLabel={() => setPage("label")}
            />
          )}
          {detail && kind === "material" && <SourceReview detail={detail} />}
          {kind !== "record" && kind !== "color" && (
            <ProductLink
              rowId={row.row_id}
              model={row.model}
              shipperId={row.shipper_id}
              onLinked={() => {
                void reload();
                onChanged();
              }}
            />
          )}
          {detail && kind === "maker" && <FactoryCard detail={detail} />}
          {detail && kind === "record" && <RecordCard detail={detail} />}
          {detail && (kind === "maker" || kind === "record") && <FactoryCases detail={detail} />}
          {/* 카드가 근거를 다 보여 주므로, 판단 정보를 못 받았을 때만 칸 근거 목록 */}
          {(!detail || kind === "spec" || kind === "color") && (
            <>
              <h4 style={{ marginBottom: 0 }}>{JUDGE.evidence.basis}</h4>
              {evidence.length === 0 ? (
                <p style={{ color: colors.needCheck }}>
                  ? {JUDGE.evidence.noEvidence}
                </p>
              ) : (
                <ol style={{ paddingLeft: space.lg, fontSize: font.md }}>
                  {evidence.map((e, i) => (
                    <li key={`${e.ref}-${i}`}>
                      <strong>{JUDGE.sources[e.source] ?? e.source}</strong>{" "}
                      {e.note}
                      {/* 성적서에 없는 항목(비소 등) 직접 넣기(12/09 LSY) — 넣기 칸은 확정 값이 있으면 숨김.
                          이미 넣은 값의 [지우기]는 확정 뒤에도 보인다(12/11: 확정하면 지울 수 없던 문제) */}
                      {e.ref.startsWith(REPORT_GAP) && (e.source === "MANUAL" || cell?.final_value == null) && (
                        <ReportGapBox
                          shipperId={row.shipper_id}
                          gapRef={e.ref}
                          entered={e.source === "MANUAL"}
                          confirmed={cell?.final_value != null}
                          clearConfirmed={() => patchCell(row.row_id, { column, clear: true })}
                          onSaved={() => {
                            onChanged();
                            onClose();
                          }}
                        />
                      )}
                    </li>
                  ))}
                </ol>
              )}
            </>
          )}
          {cell?.memo && kind !== "spec" && kind !== "color" && (
            <p style={{ color: colors.needCheck, fontSize: font.sm }}>
              ? {cell.memo}
            </p>
          )}

          <h4 style={{ marginBottom: space.xs }}>
            {JUDGE.evidence.candidates}
          </h4>
          {error !== null && <ErrorLine error={error} />}
          {!detail && error === null && <Skeleton lines={3} />}
          {detail && (
            <div role="radiogroup" style={{ display: "grid", gap: space.xs }}>
              {opts.map((o) => (
                <label
                  key={o.value + o.label}
                  style={{
                    display: "flex",
                    gap: space.sm,
                    alignItems: "baseline",
                    color: o.disabled ? colors.expired : colors.text,
                  }}
                >
                  <input
                    type="radio"
                    name="cand"
                    disabled={o.disabled}
                    checked={choice === o.value}
                    onChange={() => setChoice(o.value)}
                  />
                  <span
                    style={{
                      textDecoration: o.strike ? "line-through" : "none",
                    }}
                  >
                    {o.label}
                  </span>
                  {o.note && (
                    <span style={{ fontSize: font.sm, color: colors.muted }}>
                      {o.note}
                    </span>
                  )}
                </label>
              ))}
              {opts.length === 0 && (
                <p style={{ margin: 0, color: colors.needCheck }}>
                  ? {JUDGE.evidence.noCandidates}
                </p>
              )}
              {/* 12/03 다시 살림: 판단·수정에서도 직접 입력(맞는 후보가 없을 때) */}
              <label
                style={{ display: "flex", gap: space.sm, alignItems: "center" }}
              >
                <input
                  type="radio"
                  name="cand"
                  checked={choice === DIRECT}
                  onChange={() => setChoice(DIRECT)}
                />
                {JUDGE.evidence.direct}
                <input
                  value={direct}
                  aria-label={JUDGE.evidence.direct}
                  onFocus={() => setChoice(DIRECT)}
                  onChange={(e) => setDirect(e.target.value)}
                  style={{ flex: 1, padding: space.xs }}
                />
              </label>
            </div>
          )}
        </>
      )}
    </Modal>
  );
}
