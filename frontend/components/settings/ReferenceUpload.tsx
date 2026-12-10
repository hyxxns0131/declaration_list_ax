"use client";
// 화주설정 '자료 폴더 정리': PC에서 고른 참고자료를 저장된 기준 폴더에 사본으로 둔다. 담당: JUJ
// 여러 모델·실적 자동 분류(12/10 정정): 한꺼번에 고른 파일을 서버가 파일마다 분류(JSON 내용·파일 이름·등록 정보)하고,
// 근거가 없거나 다르면 그 파일만 '담당자 확인 필요'. 담당자는 파일별로 모델·실적번호를 지정한다.
// 승인일 입력칸 없음(12/10 HS): 원본(시험성적서 approval_date·수입신고서 accepted_date)에서만 — 없거나 다르면 그 파일만 '승인일 확인 필요'.
// 순서: 파일 선택 → 자동 분류 → 배치 경로 미리보기 → 지정 → 사본 저장. 진행 개수는 서버가 실제로 처리한 작업 수만.
// 파일·지정이 바뀌면 미리보기를 거두고 다시 분류한다. 분류·경로 판단은 모두 백엔드(이 파일은 보여 주기·입력만).
import { useEffect, useRef, useState } from "react";

import { Button } from "@/components/ui/Button";
import { colors, font, space } from "@/components/ui/tokens";
import {
  classifyReferenceUpload,
  getReferenceUploadProgress,
  previewReferenceUpload,
  saveReferenceUpload,
  type ReferenceFileStatus,
  type ReferenceFileView,
  type ReferenceItem,
  type ReferencePlan,
  type ReferenceProgress,
} from "@/lib/api/settings";
import { ApiError } from "@/lib/api/client";
import { SETTINGS } from "@/lib/text/settings";

const T = SETTINGS.referenceUpload;
const POLL_MS = 400;
const MAX_JSON_CHARS = 2_000_000;

type Status = ReferenceFileStatus | "selected" | "classified";
interface Pick {
  models: string;
  record: string;
}
interface Entry {
  id: string;
  file: File;
  text: string | null | undefined; // JSON 내용(JSON 파일만), 못 읽으면 null
  pick: Pick;
  status: Status;
  view: ReferenceFileView | null;
}

const EMPTY_PICK: Pick = { models: "", record: "" };
const DONE: Status[] = ["saved", "already"];
const fileId = (f: File) => `${f.name}|${f.size}|${f.lastModified}`;
const isDone = (e: Entry) => DONE.includes(e.status);
const splitModels = (v: string) => v.split(",").map((m) => m.trim()).filter(Boolean);

function toItem(e: Entry, send: boolean): ReferenceItem {
  return {
    name: e.file.name,
    text: e.text === undefined ? null : e.text,
    models: splitModels(e.pick.models),
    record: e.pick.record.trim(),
    send,
  };
}

/** 어느 단계에서 왜 실패했는지. 404(API 없음)·형식 검증 422는 백엔드가 이 화면보다 옛 버전일 때 난다(12/10 재현) */
function failure(step: string, error: unknown): string {
  const why = error instanceof Error ? error.message : T.failed;
  const old = error instanceof ApiError && (error.status === 404 || error.code === "invalid_input");
  return `${step}: ${why}${old ? ` ${T.serverMismatch}` : ""}`;
}

async function readText(file: File): Promise<string | null | undefined> {
  if (!/\.json$/i.test(file.name)) return undefined;
  try {
    const text = await file.text();
    return text.length > MAX_JSON_CHARS ? null : text;
  } catch {
    return null;
  }
}

const ELLIPSIS = { flex: "0 1 auto", minWidth: 0, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" } as const;

/** 저장 경로 → 공통 목적지 폴더('현품사진 및 한글표시 사항 / 모델')만, 앞의 화주 폴더 이름과 파일 이름은 뺀다 */
function folderOf(path: string): string {
  const parts = path.split("/").slice(0, -1);
  const at = parts.indexOf(T.docsDir);
  return (at >= 0 ? parts.slice(at) : parts).join(" / ");
}

/** 서버가 준 원인 전체(확인 필요는 분류 이유, 실패·미처리는 작업별 이유) */
function fullReason(e: Entry): string {
  const v = e.view;
  if (!v) return "";
  return v.reason || v.targets.map((t) => t.reason).filter(Boolean).join(" / ");
}

/** 원인 핵심만: 첫 원인의 앞부분(':' '(' ' - ' 앞까지). 원인이 여럿이면 '외 N건' */
function shortReason(e: Entry): string {
  const all = fullReason(e).split(" / ").filter(Boolean);
  if (!all.length) return T.status[e.status] ?? "";
  const head = all[0].split(/:|\(| - /)[0].trim();
  const label = e.status === "need_check" ? head : `${T.status[e.status]} — ${head}`;
  return all.length > 1 ? `${label} ${T.moreReasons(all.length - 1)}` : label;
}

function flip(set: (fn: (prev: Set<string>) => Set<string>) => void, key: string) {
  set((prev) => {
    const next = new Set(prev);
    if (next.has(key)) next.delete(key);
    else next.add(key);
    return next;
  });
}

export function ReferenceUpload({ shipperId, basis, unsaved }: {
  shipperId: string;
  basis: string;
  unsaved: boolean;
}) {
  const [open, setOpen] = useState(false);
  const [entries, setEntries] = useState<Entry[]>([]);
  const [detail, setDetail] = useState<Set<string>>(new Set()); // [자세히] 펼친 항목
  const [picking, setPicking] = useState<Set<string>>(new Set()); // [지정] 펼친 파일
  const [plan, setPlan] = useState<ReferencePlan | null>(null); // 저장에 쓸 미리보기(key)
  const [notice, setNotice] = useState("");
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState<"" | "classify" | "preview" | "save">("");
  const [progress, setProgress] = useState<ReferenceProgress | null>(null);
  const [lastRun, setLastRun] = useState<ReferencePlan | null>(null);
  const alive = useRef(true);
  const round = useRef(0); // 늦게 온 분류 응답은 버린다
  useEffect(() => {
    alive.current = true;
    return () => {
      alive.current = false;
    };
  }, []);
  // 화주가 바뀌면 고른 파일·결과를 비운다(다른 화주 폴더에 두지 않게)
  useEffect(() => {
    round.current += 1;
    setEntries([]);
    setPlan(null);
    setLastRun(null);
    setNotice("");
    setMessage("");
    setDetail(new Set());
    setPicking(new Set());
  }, [shipperId]);
  if (basis !== "model" && basis !== "record") return null;

  const pending = entries.filter((e) => !isDone(e));
  const sendable = entries.filter((e) => e.status === "planned");
  const jobs = sendable.reduce((n, e) => n + (e.view?.targets.length ?? 0), 0);
  const retryable = entries.some((e) => e.status === "failed" || e.status === "skipped");

  /** 서버 분류 결과(파일 이름별)를 목록에 옮긴다 — 이미 배치한 파일은 그대로 */
  function merge(list: Entry[], result: ReferencePlan, previewed: boolean): Entry[] {
    const byName = new Map(result.files.map((f) => [f.name, f]));
    return list.map((e) => {
      const v = byName.get(e.file.name);
      if (!v || isDone(e)) return e;
      const status: Status = v.status === "need_check" ? "need_check" : previewed ? "planned" : "classified";
      return { ...e, view: v, status };
    });
  }

  /** 목록이 바뀔 때마다: 미리보기를 거두고 다시 자동 분류(Drive 안 봄) */
  async function reclassify(list: Entry[]) {
    if (plan) setMessage(T.stale);
    setPlan(null);
    const base = list.map((e) => (isDone(e) ? e : { ...e, status: "selected" as Status }));
    setEntries(base);
    if (!base.length || !shipperId) {
      return;
    }
    const mine = ++round.current;
    setBusy("classify");
    try {
      const result = await classifyReferenceUpload(shipperId, base.map((e) => toItem(e, !isDone(e))));
      if (!alive.current || mine !== round.current) return;
      setEntries((now) => merge(now, result, false));
    } catch (error) {
      if (alive.current && mine === round.current) setMessage(failure(T.classifyFailed, error));
    } finally {
      if (alive.current && mine === round.current) setBusy("");
    }
  }

  async function addFiles(picked: File[]) {
    const next = [...entries];
    let dup = 0;
    const sameName: string[] = [];
    for (const file of picked) {
      const id = fileId(file);
      if (next.some((e) => e.id === id)) {
        dup += 1;
        continue;
      }
      if (next.some((e) => e.file.name.toLowerCase() === file.name.toLowerCase())) {
        sameName.push(file.name);
        continue;
      }
      next.push({ id, file, text: await readText(file), pick: EMPTY_PICK, status: "selected", view: null });
    }
    setLastRun(null);
    setNotice([dup ? T.duplicate(dup) : "", sameName.length ? T.sameName(sameName.join(", ")) : ""].filter(Boolean).join(" "));
    await reclassify(next);
  }

  function removeEntry(id: string) {
    void reclassify(entries.filter((e) => e.id !== id));
  }

  function clearAll() {
    round.current += 1;
    setEntries([]);
    setPlan(null);
    setLastRun(null);
    setNotice("");
    setMessage("");
    setBusy("");
    setDetail(new Set());
    setPicking(new Set());
  }

  function setPick(id: string, field: keyof Pick, value: string) {
    void reclassify(entries.map((e) => (e.id === id ? { ...e, pick: { ...e.pick, [field]: value } } : e)));
  }

  async function preview() {
    if (busy || !shipperId || unsaved || !pending.length) return;
    setBusy("preview");
    setMessage("");
    try {
      const result = await previewReferenceUpload(shipperId, entries.map((e) => toItem(e, !isDone(e))));
      if (!alive.current) return;
      setPlan(result);
      const next = merge(entries, result, true);
      setEntries(next);
      if (!next.some((e) => e.status === "planned")) setMessage(T.nothingToSend);
    } catch (error) {
      setMessage(failure(T.previewFailed, error));
      setPlan(null);
    } finally {
      if (alive.current) setBusy("");
    }
  }

  async function save() {
    if (busy || !shipperId || unsaved || !plan || !sendable.length) return;
    const key = plan.key;
    const sent = new Set(sendable.map((e) => e.id));
    setBusy("save");
    setMessage("");
    setProgress(null);
    let finished = false;
    const poll = async () => {
      while (!finished && alive.current) {
        try {
          const p = await getReferenceUploadProgress(shipperId, key);
          if (!finished && alive.current && p.total > 0) setProgress(p);
        } catch {
          // 진행 조회 실패는 저장에 영향 없음 — 숫자를 만들지 않고 다음 차례에
        }
        await new Promise((r) => window.setTimeout(r, POLL_MS));
      }
    };
    void poll();
    try {
      const result = await saveReferenceUpload(
        shipperId,
        entries.map((e) => toItem(e, sent.has(e.id))),
        sendable.map((e) => e.file),
        key,
      );
      if (!alive.current) return;
      const byName = new Map(result.files.map((f) => [f.name, f]));
      setEntries((list) =>
        list.map((e) => {
          const v = byName.get(e.file.name);
          return sent.has(e.id) && v ? { ...e, view: v, status: v.status } : e;
        }),
      );
      setLastRun(result);
      setPlan(null);
    } catch (error) {
      setMessage(failure(T.saveFailed, error));
      setPlan(null); // 저장 요청 자체가 실패(경로 바뀜 등): 배치 예정을 거두고 다시 미리보기하게
      setEntries((list) => list.map((e) => (e.status === "planned" ? { ...e, status: "classified" } : e)));
    } finally {
      finished = true;
      if (alive.current) {
        setBusy("");
        setProgress(null);
      }
    }
  }

  const statusLine =
    busy === "save"
      ? progress
        ? T.progress(progress.total, progress.done)
        : T.sending
      : busy === "preview"
        ? T.previewing
        : busy === "classify"
          ? T.classifying
          : message;
  const need = entries.filter((e) => e.status === "need_check").length;
  const statusText = (s: Status) => (s === "classified" ? T.auto : T.status[s] ?? s);
  const bad = (s: string) => s === "need_check" || s === "failed";
  // 배치 경로 미리보기 아래: 정상 파일은 공통 목적지 폴더별로, 확인 필요·실패·미처리는 '파일명: 원인' 한 줄로(보여 주기만)
  const groupMap = new Map<string, { name: string; copy: string; state: string; evidence: string }[]>();
  for (const e of entries) {
    const v = e.view;
    if (!v || e.status === "need_check" || e.status === "failed" || e.status === "skipped") continue; // 아래 '파일명: 원인' 줄에만
    for (const t of v.targets) {
      const folder = folderOf(t.path);
      const state = t.status === "planned" ? "" : T.status[t.status] ?? t.status;
      const list = groupMap.get(folder) ?? [];
      list.push({ name: e.file.name, copy: v.copy_name, state, evidence: v.evidence.join(" / ") });
      groupMap.set(folder, list);
    }
  }
  const groups = [...groupMap].map(([folder, files]) => ({ folder, files }));
  const problems = entries.filter((e) => e.status === "need_check" || e.status === "failed" || e.status === "skipped");

  return (
    <div style={{ marginTop: space.xs }}>
      <Button small disabled={unsaved || !shipperId || busy === "preview" || busy === "save"} onClick={() => setOpen(!open)}>
        {open ? T.close : T.open}
      </Button>
      {open && !unsaved && (
        <fieldset disabled={busy === "preview" || busy === "save"} style={{ marginTop: space.xs }}>
          <legend>{T.legend}</legend>
          <p>{T.scope}</p>
          <p>{basis === "model" ? T.byModel : T.byRecord}</p>
          <p>{T.unclear}</p>
          <p style={{ color: colors.muted, fontSize: font.sm }}>{T.steps}</p>
          <div>
            <label>
              {T.files}{" "}
              <input
                type="file"
                multiple
                accept=".json,.xlsx,.pdf,.png,.jpg,.jpeg"
                onChange={(event) => {
                  const picked = Array.from(event.target.files ?? []);
                  event.target.value = ""; // 같은 파일을 다시 골라도 onChange가 오게(중복은 목록에서 막음)
                  void addFiles(picked);
                }}
              />
            </label>
          </div>
          {notice && <p role="note" style={{ color: colors.needCheck, fontSize: font.sm }}>{notice}</p>}
          {entries.length > 0 && (
            <div style={{ margin: `${space.xs}px 0` }}>
              <strong data-testid="ref-summary">{T.selected(entries.length)}</strong>{" "}
              <Button small onClick={clearAll}>{T.clear}</Button>
              <ul aria-label={T.fileList} style={{ listStyle: "none", margin: `${space.xs}px 0`, padding: 0, fontSize: font.md }}>
                {entries.map((e) => (
                  <li
                    key={e.id}
                    data-name={e.file.name}
                    style={{ display: "flex", alignItems: "center", gap: space.xs, maxWidth: 640 }}
                  >
                    <span title={e.file.name} style={ELLIPSIS}>{e.file.name}</span>
                    <span data-role="status" style={{ flexShrink: 0, color: bad(e.status) ? colors.needCheck : colors.muted }}>
                      · {statusText(e.status)}
                    </span>
                    <Button small onClick={() => removeEntry(e.id)} aria-label={`${T.remove} ${e.file.name}`}>
                      {T.remove}
                    </Button>
                  </li>
                ))}
              </ul>
            </div>
          )}
          <Button small disabled={!pending.length || busy !== ""} onClick={() => void preview()}>
            {retryable && !plan ? T.retry : T.preview}
          </Button>{" "}
          {plan && sendable.length > 0 && (
            <Button small disabled={busy !== ""} onClick={() => void save()}>
              {T.save(sendable.length, jobs)}
            </Button>
          )}
          {(groups.length > 0 || problems.length > 0) && (
            <div data-testid="ref-explain" style={{ fontSize: font.sm, margin: `${space.xs}px 0` }}>
              {groups.map((g) => (
                <div key={g.folder} data-role="group" style={{ marginBottom: space.xs }}>
                  <strong>{T.placeAt(g.folder)}</strong>{" "}
                  <Button small onClick={() => flip(setDetail, `g:${g.folder}`)}>
                    {detail.has(`g:${g.folder}`) ? T.hide : T.more}
                  </Button>
                  <div style={{ color: colors.muted }}>
                    {g.files.map((f) => `${f.name}${f.state ? ` (${f.state})` : ""}`).join(", ")}
                  </div>
                  {detail.has(`g:${g.folder}`) && (
                    <ul data-role="detail" style={{ margin: 0, paddingLeft: space.lg, color: colors.muted }}>
                      {g.files.map((f) => (
                        <li key={f.name}>
                          {f.name}
                          {f.copy !== f.name ? ` → ${T.copyName(f.copy)}` : ""}
                          {f.evidence ? ` — ${T.evidence}: ${f.evidence}` : ""}
                        </li>
                      ))}
                    </ul>
                  )}
                </div>
              ))}
              {problems.map((e) => (
                <div key={e.id} data-role="problem" style={{ marginBottom: space.xs }}>
                  <span style={{ color: colors.needCheck }}>
                    {e.file.name}: {shortReason(e)}
                  </span>{" "}
                  <Button small onClick={() => flip(setDetail, e.id)}>{detail.has(e.id) ? T.hide : T.more}</Button>
                  {e.status === "need_check" && (
                    <>
                      {" "}
                      <Button small onClick={() => flip(setPicking, e.id)}>{T.pick}</Button>
                    </>
                  )}
                  {detail.has(e.id) && (
                    <div data-role="detail" style={{ color: colors.muted }}>
                      {fullReason(e)}
                      {e.view && e.view.evidence.length > 0 && <div>{T.evidence}: {e.view.evidence.join(" / ")}</div>}
                    </div>
                  )}
                  {picking.has(e.id) && e.status === "need_check" && (
                    <div data-role="pick">
                      {T.pickTitle}:{" "}
                      <label>
                        {T.pickModels}{" "}
                        <input value={e.pick.models} onChange={(ev) => setPick(e.id, "models", ev.target.value)} />
                      </label>{" "}
                      <label>
                        {T.pickRecord}{" "}
                        <input value={e.pick.record} inputMode="numeric" onChange={(ev) => setPick(e.id, "record", ev.target.value)} />
                      </label>
                    </div>
                  )}
                </div>
              ))}
            </div>
          )}
          {plan && need > 0 && (
            <p data-testid="ref-excluded" role="note" style={{ color: colors.needCheck, fontSize: font.sm }}>
              {T.excluded(need)}
            </p>
          )}
          {lastRun && (
            <div data-testid="ref-result">
              <strong>
                {T.resultJobs(lastRun.saved ?? 0, lastRun.already ?? 0, lastRun.failed ?? 0, lastRun.skipped ?? 0)}
              </strong>
              <div>
                {T.resultFiles(
                  lastRun.files_by_status?.saved ?? 0,
                  lastRun.files_by_status?.already ?? 0,
                  lastRun.files_by_status?.failed ?? 0,
                  lastRun.files_by_status?.skipped ?? 0,
                  need,
                )}
              </div>
            </div>
          )}
          <div role="status">{statusLine}</div>
        </fieldset>
      )}
    </div>
  );
}
