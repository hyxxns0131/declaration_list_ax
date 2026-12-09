"use client";
// 행 상세 패널 (기능 3 프로토타입 반영, 시연 피드백 ③): 재질 근거 카드 4개 + 제조업소 + 정밀검사 실적.
// 재질 카드 4개는 화주 설정 material_source_order 순서대로(백엔드가 실제로 쓴 순서 detail.material.order).
// 값을 바꾸지 않는다 — 고르기는 칸 옆 ⓘ(JudgeEvidence). props: row, onClose. 담당: LSY
import { useEffect, useState } from "react";

import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { Card } from "@/components/ui/Card";
import { Modal } from "@/components/ui/Modal";
import { ErrorLine, Skeleton } from "@/components/ui/StateBox";
import { colors, font, space } from "@/components/ui/tokens";
import { LabelReadBox } from "@/components/judge/LabelReadBox";
import { SourceDetailButton, linkText } from "@/components/judge/SourceDetailButton";
import { factoryAi, getJudge, getModelDocs, pickModelDoc } from "@/lib/api/judge";
import type { FactoryAiOut } from "@/lib/api/judge";
import { fmtDate, shown } from "@/lib/format";
import { JUDGE } from "@/lib/text/judge";
import type { Evidence, HistoryRow } from "@/lib/types/history";
import type { JudgeDetail, ModelDocs, RecordCandidate } from "@/lib/types/judge";

const D = JUDGE.detail;
const SRC = JUDGE.sources;
const DEFAULT_ORDER = ["HISTORY", "IMPORT_DECL", "TEST_REPORT", "PHOTO"];

const box = {
  border: `1px solid ${colors.border}`,
  borderRadius: 10,
  padding: space.sm,
  minWidth: 0,
  fontSize: font.sm,
  lineHeight: 1.55,
} as const;
const list = { margin: `${space.xs}px 0 0`, padding: 0, listStyle: "none" } as const;
const item = { borderTop: `1px solid ${colors.border}`, padding: `${space.xs}px 0` } as const;

function matches(src: string, e: Evidence): boolean {
  return src === "PHOTO" ? e.source === "PHOTO" || e.source === "LABEL" : e.source === src;
}

type DocFile = ModelDocs["files"][number];
// 사진·라벨 중 이 모델과 이름이 안 맞고 고르지도 않은 것은 접음(서류·폴더는 늘 보임). 맞는 사진이 하나도 없으면 다 보임
const isPhoto = (f: DocFile) => f.kind === "image" || f.kind === "excel";
const folded = (fs: DocFile[]) => {
  const photos = fs.filter(isPhoto);
  if (!photos.some((f) => f.chosen || (f.score ?? 0) > 0)) return new Set<string>();
  return new Set(photos.filter((f) => !f.chosen && !((f.score ?? 0) > 0)).map((f) => f.id));
};
const hiddenCount = (fs: DocFile[]) => folded(fs).size;
const shownFiles = (fs: DocFile[], more: boolean) => {
  const hide = folded(fs);
  const rank = (f: DocFile) => (f.chosen ? 0 : !isPhoto(f) ? 1 : (f.score ?? 0) > 0 ? 2 : 3);
  return fs.filter((f) => more || !hide.has(f.id)).sort((a, b) => rank(a) - rank(b) || (b.score ?? 0) - (a.score ?? 0));
};
// 재질 카드 ④ 안: 드라이브 모델 자료 목록(가린 이름·종류만). 원본은 화주 정보가 있어 화면으로 받지 않는다(담당자 요청 11/30)
function ModelDocsList({ rowId }: { rowId: string }) {
  const [docs, setDocs] = useState<ModelDocs | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [open, setOpen] = useState(false);
  const [more, setMore] = useState(false);
  useEffect(() => {
    setDocs(null);
    setError(null);
    getModelDocs(rowId).then(setDocs).catch(setError);
  }, [rowId]);
  return (
    <div style={{ marginTop: space.xs, borderTop: `1px solid ${colors.border}`, paddingTop: space.xs }}>
      <div style={{ fontWeight: 700 }}>{D.docsTitle}</div>
      {error !== null && <ErrorLine error={error} />}
      {docs === null && error === null && <span style={{ color: colors.muted }}>{D.docsLoading}</span>}
      {docs && !docs.ok && <div style={{ color: colors.muted }}>{docs.reason}</div>}
      {docs?.ok && (
        <div style={{ display: "flex", gap: space.xs, alignItems: "center", flexWrap: "wrap", fontSize: font.sm }}>
          <button type="button" onClick={() => setOpen(true)} style={linkText} title={D.docsOpen}>
            {D.docsCount(docs.files.length)}
          </button>
        </div>
      )}
      {open && docs?.ok && (
        <Modal title={D.docsTitle} onClose={() => setOpen(false)} width={560}>
          <div style={{ display: "flex", gap: space.sm, alignItems: "center", flexWrap: "wrap" }}>
            <span style={{ color: colors.muted, wordBreak: "break-all" }}>{docs.path}</span>
            {/* 드라이브에서 이 폴더 바로 열기(12/08 LSY) */}
            {docs.folder_url && (
              <a href={docs.folder_url} target="_blank" rel="noreferrer" style={{ textDecoration: "none" }}>
                <Button small>{D.docsDrive}</Button>
              </a>
            )}
          </div>
          <div style={{ color: colors.muted }}>{D.docsPrivate}</div>
          {/* 12/08 LSY: 보라색 안내 문구 뺌. 사진이 많으면 이 모델과 이름이 맞는 것·고른 것만 먼저, 나머지는 접음 */}
          <ul style={list}>
            {shownFiles(docs.files, more).map((f) => (
              <li key={f.id} style={item}>
                <Badge tone={f.kind === "precise" ? "needCheck" : "info"}>{D.docsKind[f.kind] ?? f.kind}</Badge>{" "}
                <span style={{ wordBreak: "break-all" }}>{f.name}</span>
                {docs.basis === "record" && f.kind !== "folder" && (
                  <>
                    {(f.score ?? 0) > 0 && <span style={{ color: colors.muted, fontSize: font.sm }}> · {D.docsNameHit(f.score ?? 0)}</span>}{" "}
                    <button
                      type="button"
                      style={{ ...linkText, fontWeight: f.chosen ? 700 : 400, color: f.chosen ? colors.ok : undefined }}
                      onClick={() =>
                        pickModelDoc(rowId, f.id, !f.chosen)
                          .then(() => getModelDocs(rowId).then(setDocs))
                          .catch(setError)
                      }
                    >
                      {f.chosen ? D.docsPicked : D.docsPick}
                    </button>
                  </>
                )}
              </li>
            ))}
          </ul>
          {hiddenCount(docs.files) > 0 && (
            <button type="button" style={linkText} onClick={() => setMore((m) => !m)}>
              {more ? D.docsLess : D.docsMore(hiddenCount(docs.files))}
            </button>
          )}
        </Modal>
      )}
    </div>
  );
}

export function MaterialCards({
  detail,
  rowId,
  model,
  shipperId,
  onChanged,
  onOpenLabel,
}: {
  detail: JudgeDetail;
  rowId: string;
  model: string;
  shipperId: string;
  onChanged: () => void;
  onOpenLabel?: () => void; // 있으면 라벨 읽기를 칸 안에 펼치지 않고 버튼만(근거 창 안 다음 쪽, 12/03)
}) {
  const ev = detail.material?.evidence ?? [];
  const order = detail.material?.order?.length ? detail.material.order : DEFAULT_ORDER;
  const used = ev.find((e) => e.source !== "RULE" && e.source !== "PHOTO" && e.source !== "LABEL")?.source;
  return (
    <div>
      <div style={{ fontWeight: 700, marginBottom: space.xs }}>
        {D.materialTitle} <span style={{ color: colors.muted, fontWeight: 400 }}>· {D.materialOrder}</span>
      </div>
      <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(180px, 1fr))", gap: space.sm }}>
        {order.map((src, i) => {
          const hits = ev.filter((e) => matches(src, e));
          const isUsed = used === src;
          return (
            <section
              key={src}
              aria-label={`${i + 1}. ${SRC[src] ?? src}`}
              style={{
                ...box,
                borderColor: isUsed ? colors.primary : colors.border,
                background: isUsed ? colors.primarySoft : "transparent",
              }}
            >
              <div style={{ display: "flex", justifyContent: "space-between", gap: space.xs }}>
                <b>
                  {i + 1}. {SRC[src] ?? src}
                  {src === "PHOTO" && ` · ${SRC.LABEL}`}
                </b>
                {isUsed ? (
                  <Badge tone="ok">✓ {D.used}</Badge>
                ) : hits.length ? (
                  <Badge tone="needCheck">{D.other}</Badge>
                ) : (
                  <Badge>{D.empty}</Badge>
                )}
              </div>
              {hits.length > 0 && (
                <ul style={list}>
                  {hits.map((e) => (
                    <li key={`${e.source}-${e.ref}-${e.note}`} style={item}>
                      {src !== "PHOTO" && e.ref ? (
                        <SourceDetailButton rowId={rowId} source={e.source} refId={e.ref} title={SRC[src] ?? src}>
                          {e.note}
                        </SourceDetailButton>
                      ) : (
                        e.note
                      )}
                    </li>
                  ))}
                </ul>
              )}
              {src === "PHOTO" && <p style={{ margin: `${space.xs}px 0 0`, color: colors.muted }}>{D.photoNote}</p>}
              {src === "PHOTO" && <ModelDocsList rowId={rowId} />}
              {src === "PHOTO" &&
                (onOpenLabel ? (
                  <Button small onClick={onOpenLabel}>
                    {D.label.open}
                  </Button>
                ) : (
                  <LabelReadBox rowId={rowId} model={model} shipperId={shipperId} onChanged={onChanged} />
                ))}
            </section>
          );
        })}
      </div>
      {(detail.material?.candidates?.length ?? 0) > 1 && (
        <p style={{ margin: `${space.xs}px 0 0`, color: colors.needCheck }}>
          ? {JUDGE.evidence.candidates}: {detail.material?.candidates.join(" / ")}
        </p>
      )}
    </div>
  );
}

/** 📎 자료 확인: 수입신고서·라벨 재질 나란히 + 다른 점(12/04 LSY). 패널·[근거] 창 공용 */
export function SourceReview({ detail }: { detail: JudgeDetail }) {
  const lines = detail.source_review ?? [];
  if (!lines.length) return null;
  return (
    <div style={{ fontSize: font.sm, background: colors.bgSubtle, padding: space.sm, borderRadius: 8 }}>
      {lines.map((ln, i) => (
        <div
          key={i}
          style={{
            paddingLeft: i === 0 ? 0 : space.md,
            fontWeight: i === 0 ? 600 : undefined,
            color: ln.startsWith("⚠️") || ln.startsWith("칸 재질에 없는") ? colors.needCheck : undefined,
          }}
        >
          {ln}
        </div>
      ))}
    </div>
  );
}

/** 제조사 미확정일 때 공장별 실적 결론(12/04 LSY). 패널·[근거] 창 공용 */
export function FactoryCases({ detail }: { detail: JudgeDetail }) {
  const lines = detail.factory_cases ?? [];
  if (!lines.length) return null;
  return (
    <div style={{ fontSize: font.sm, background: colors.needCheckSoft, padding: space.sm, borderRadius: 8 }}>
      <div style={{ fontWeight: 600 }}>공장이 아직 확정되지 않음 → 공장별 실적 결론</div>
      {lines.map((ln) => (
        <div key={ln} style={{ paddingLeft: space.md }}>
          {ln}
        </div>
      ))}
    </div>
  );
}

export function FactoryCard({ detail }: { detail: JudgeDetail }) {
  const m = detail.maker;
  const [ai, setAi] = useState<FactoryAiOut | null>(null);
  const [aiBusy, setAiBusy] = useState(false);
  const [aiErr, setAiErr] = useState<unknown>(null);
  // AI 주소 비교(12/09, 제안서 3번): 주소와 후보가 있을 때만, 누를 때만 부른다
  const canAi = !!m?.address && (m?.candidates?.length ?? 0) > 0;
  const runAi = async () => {
    setAiBusy(true);
    setAiErr(null);
    try {
      setAi(await factoryAi(detail.row_id));
    } catch (e) {
      setAiErr(e);
    } finally {
      setAiBusy(false);
    }
  };
  const verdictOf = (code: string) => ai?.results.find((r) => r.code === code);
  return (
    <section style={box}>
      <b>{D.factoryTitle}</b>
      <p style={{ margin: `${space.xs}px 0 0`, color: colors.muted }}>{JUDGE.evidence.docAddress(m?.address ?? "")}</p>
      {m?.rule && (
        <p style={{ margin: `${space.xs}px 0 0`, color: colors.muted, fontSize: font.sm }}>
          {JUDGE.evidence.makerRule(m.rule.min_score, m.rule.min_gap)} {JUDGE.evidence.makerPast(m.rule.prefer_past)}
        </p>
      )}
      {m?.candidates?.length ? (
        <ul style={list}>
          {m.candidates.map((c) => (
            <li key={c.code} style={item}>
              <b>{c.code}</b>{" "}
              {c.status && <Badge tone={c.status === "선택" ? "ok" : c.status === "제외" ? "neutral" : "info"}>{c.status}</Badge>}
              {c.past && <> <Badge tone="neutral">{D.factoryPast}</Badge></>}
              {c.doc_best && <> <Badge tone="neutral">{D.factoryDocBest}</Badge></>}
              <div style={{ color: colors.muted }}>{c.address}</div>
              {typeof c.score === "number" && <div>{JUDGE.evidence.score(c.score, m?.rule?.min_score)}</div>}
              {verdictOf(c.code) && (
                <div style={{ fontSize: font.sm }}>
                  <Badge tone={verdictOf(c.code)?.verdict === "same" ? "info" : "neutral"}>AI: {D.factoryAiVerdict[verdictOf(c.code)?.verdict ?? "unknown"]}</Badge>{" "}
                  <span style={{ color: colors.muted }}>{verdictOf(c.code)?.reason}</span>
                </div>
              )}
            </li>
          ))}
        </ul>
      ) : (
        <p style={{ margin: `${space.xs}px 0 0`, color: colors.muted }}>{D.noCandidates}</p>
      )}
      {(m?.notes ?? []).map((n) => (
        <p key={n} style={{ margin: `${space.xs}px 0 0` }}>
          {n}
        </p>
      ))}
      {canAi && (
        <div style={{ marginTop: space.xs, display: "grid", gap: 4 }}>
          <div>
            <Button small disabled={aiBusy} onClick={runAi} title={D.factoryAiHint}>
              {aiBusy ? D.factoryAiBusy : D.factoryAi}
            </Button>
          </div>
          {ai && <p style={{ margin: 0, fontSize: font.sm, fontWeight: 600 }}>{ai.ok ? (ai.pick ? D.factoryAiPick(ai.pick) : D.factoryAiNone) : ai.note}</p>}
          {aiErr !== null && <ErrorLine error={aiErr} />}
        </div>
      )}
    </section>
  );
}

function RecordLine({ c }: { c: RecordCandidate }) {
  const tone = c.status === "선택" ? "ok" : c.status === "제외" ? "neutral" : "info";
  return (
    <li style={item}>
      <b style={{ textDecoration: c.expired ? "line-through" : "none", color: c.expired ? colors.muted : colors.text }}>
        {c.value}
      </b>{" "}
      {c.status && <Badge tone={tone}>{D.status[c.status] ?? c.status}</Badge>}
      <div style={{ color: colors.muted }}>
        {c.materials.join(", ")} · ~{fmtDate(c.expires_on)}
      </div>
      {c.checks && (
        <div>
          {Object.entries(c.checks).map(([k, ok]) => (
            <span key={k} style={{ marginRight: space.sm, color: ok ? colors.ok : colors.mismatch }}>
              {ok ? "✓" : "✗"} {k}
            </span>
          ))}
        </div>
      )}
      {c.reason && <div style={{ color: c.status === "제외" ? colors.mismatch : colors.muted }}>{c.reason}</div>}
    </li>
  );
}

export function RecordCard({ detail }: { detail: JudgeDetail }) {
  const r = detail.record;
  // 선택된 실적을 맨 위에, 제외된 실적은 접어서 아래에(이유 확인용, 11/30 LSY 요청)
  const all = r?.candidates ?? [];
  const top = all.filter((c) => c.status !== "제외");
  const others = all.filter((c) => c.status === "제외");
  top.sort((a, b) => Number(b.status === "선택") - Number(a.status === "선택"));
  return (
    <section style={box}>
      <b>{D.recordTitle}</b>
      {r?.basis_date && <p style={{ margin: `${space.xs}px 0 0`, color: colors.muted }}>{D.basis(fmtDate(r.basis_date))}</p>}
      {r?.factory && (
        <p style={{ margin: 0, color: r.factory.basis === "서류 주소" ? colors.muted : colors.needCheck }}>
          {D.factoryBasis(r.factory.code, r.factory.basis)}
        </p>
      )}
      {all.length ? (
        <>
          <ul style={list}>
            {top.map((c) => (
              <RecordLine key={c.record_no} c={c} />
            ))}
          </ul>
          {others.length > 0 && (
            <details style={{ marginTop: space.xs }}>
              <summary style={{ cursor: "pointer", color: colors.muted }}>{D.othersTitle(others.length)}</summary>
              <ul style={list}>
                {others.map((c) => (
                  <RecordLine key={c.record_no} c={c} />
                ))}
              </ul>
            </details>
          )}
        </>
      ) : (
        <p style={{ margin: `${space.xs}px 0 0`, color: colors.muted }}>{D.noCandidates}</p>
      )}
    </section>
  );
}

export function JudgeDetailPanel({ row, onClose }: { row: HistoryRow; onClose: () => void }) {
  const [detail, setDetail] = useState<JudgeDetail | null>(null);
  const [error, setError] = useState<unknown>(null);

  useEffect(() => {
    setDetail(null);
    setError(null);
    getJudge(row.row_id).then(setDetail).catch(setError);
  }, [row.row_id]);

  const name = String(shown(row.cells["한글 제품명(모델넘버)"]) ?? row.model);
  const note = String(shown(row.cells["비고"]) ?? "");

  return (
    <Card
      title={name}
      actions={
        <Button small variant="ghost" onClick={onClose}>
          {D.close}
        </Button>
      }
    >
      {note && (
        <p style={{ margin: `0 0 ${space.sm}px`, color: colors.needCheck, fontSize: font.sm, whiteSpace: "pre-line" }}>
          {note}
        </p>
      )}
      {error !== null && <ErrorLine error={error} />}
      {detail === null && error === null && <Skeleton lines={4} />}
      {detail && (
        <div style={{ display: "grid", gap: space.md }}>
          <MaterialCards
            detail={detail}
            rowId={row.row_id}
            model={row.model}
            shipperId={row.shipper_id}
            onChanged={() => getJudge(row.row_id).then(setDetail).catch(setError)}
          />
          <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(300px, 1fr))", gap: space.md }}>
            <FactoryCard detail={detail} />
            <RecordCard detail={detail} />
          </div>
          <FactoryCases detail={detail} />
          <SourceReview detail={detail} />
        </div>
      )}
    </Card>
  );
}
