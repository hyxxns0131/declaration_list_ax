"use client";
// 화주설정 '자료 폴더 정리': PC에서 고른 참고자료를 저장된 기준 폴더에 사본으로 둔다. 담당: JUJ
// 여러 모델·실적 자동 분류(12/10 정정): 한꺼번에 고른 파일을 서버가 파일마다 분류(JSON 내용·파일 이름·등록 정보)하고,
// 근거가 없거나 다르면 그 파일만 '담당자 확인 필요'. 담당자는 파일별로 모델·실적번호를 지정한다.
// 승인일 입력칸 없음(12/10 HS): 원본(시험성적서 approval_date·수입신고서 accepted_date)에서만 — 없거나 다르면 그 파일만 '승인일 확인 필요'.
// 순서: 파일 선택 → 자동 분류 → 배치 경로 미리보기 → 지정 → 사본 저장. 진행 개수는 서버가 실제로 처리한 작업 수만.
// 파일·지정이 바뀌면 미리보기를 거두고 다시 분류한다. 분류·경로 판단은 모두 백엔드(이 파일은 보여 주기·입력만).
// 선적서류 함께(12/10): JSON이 아닌 파일은 고를 때 서버가 내용을 확인(종류·B/L 근거, sha256 키만 받음)한다.
// 선적서류는 화주 폴더 / 선적서류 / B/L 폴더(12/11), B/L을 못 찾거나 후보가 여럿이면 그 파일만 보류 → B/L 고르기·입력.
// [폴더 선택](12/11): B/L 폴더째 고르면 하위 폴더·파일 구조 그대로(이름 = '폴더/…/파일' 경로). B/L은 묶음 단위로 정하고
// 정하지 못하면 그 묶음만 보류(묶음에 B/L 하나 지정). 저장되면 접수 목록 캐시를 새로 받아 화주설정 목록에 보이게 한다.
import { useEffect, useRef, useState } from "react";

import { refresh as refreshDriveList } from "@/components/settings/driveFolderCache";

import { Button } from "@/components/ui/Button";
import { colors, font, space } from "@/components/ui/tokens";
import {
  classifyReferenceUpload,
  getReferenceUploadProgress,
  inspectReferenceUpload,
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
  bl: string; // 선적서류 B/L 지정
}
interface Entry {
  id: string;
  key: string; // 고른 이름: 폴더 선택이면 '폴더/…/파일' 경로, 아니면 파일 이름(서버로 가는 이름)
  file: File;
  text: string | null | undefined; // JSON 내용(JSON 파일만), 못 읽으면 null
  sha256: string; // JSON이 아닌 파일: 서버 내용 확인 키(못 받았으면 빈 값)
  pick: Pick;
  status: Status;
  view: ReferenceFileView | null;
}

const EMPTY_PICK: Pick = { models: "", record: "", bl: "" };
const DONE: Status[] = ["saved", "already"];
const relPath = (f: File) => (f.webkitRelativePath || f.name).replace(/\\/g, "/");
const fileId = (f: File) => `${relPath(f)}|${f.size}|${f.lastModified}`;
const isDone = (e: Entry) => DONE.includes(e.status);
const splitModels = (v: string) => v.split(",").map((m) => m.trim()).filter(Boolean);

function toItem(e: Entry, send: boolean): ReferenceItem {
  return {
    name: e.key,
    text: e.text === undefined ? null : e.text,
    models: splitModels(e.pick.models),
    record: e.pick.record.trim(),
    send,
    sha256: e.sha256,
    bl: e.pick.bl.trim().toUpperCase(),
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

/** 저장 경로 → 실제 폴더 경로(화주 폴더부터, 파일 이름만 뺀다) */
function folderOf(path: string): string {
  return path.split("/").slice(0, -1).join(" / ");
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
  const [busy, setBusy] = useState<"" | "inspect" | "classify" | "preview" | "save">("");
  const [progress, setProgress] = useState<ReferenceProgress | null>(null);
  const [lastRun, setLastRun] = useState<ReferencePlan | null>(null);
  const alive = useRef(true);
  const folderInput = useRef<HTMLInputElement | null>(null);
  // [폴더 선택]: 표준 속성이 아니라 JSX 타입에 없어 직접 붙인다(Chrome·Edge 지원, 하위 폴더 파일까지 경로와 함께 옴)
  useEffect(() => {
    folderInput.current?.setAttribute("webkitdirectory", "");
  });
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
  const hasBasis = basis === "model" || basis === "record"; // 없으면 선적서류만(참고자료는 서버가 기준 저장을 요구)

  const pending = entries.filter((e) => !isDone(e));
  const sendable = entries.filter((e) => e.status === "planned");
  const jobs = sendable.reduce((n, e) => n + (e.view?.targets.length ?? 0), 0);
  const retryable = entries.some((e) => e.status === "failed" || e.status === "skipped");

  /** 서버 분류 결과(파일 이름별)를 목록에 옮긴다 — 이미 배치한 파일은 그대로 */
  function merge(list: Entry[], result: ReferencePlan, previewed: boolean): Entry[] {
    const byName = new Map(result.files.map((f) => [f.name, f]));
    return list.map((e) => {
      const v = byName.get(e.key);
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
    const added: Entry[] = [];
    let dup = 0;
    const sameName: string[] = [];
    for (const file of picked) {
      const id = fileId(file);
      if (next.some((e) => e.id === id)) {
        dup += 1;
        continue;
      }
      const key = relPath(file);
      if (next.some((e) => e.key.toLowerCase() === key.toLowerCase())) {
        sameName.push(key);
        continue;
      }
      const entry: Entry = { id, key, file, text: await readText(file), sha256: "", pick: EMPTY_PICK, status: "selected", view: null };
      next.push(entry);
      added.push(entry);
    }
    setLastRun(null);
    setNotice([dup ? T.duplicate(dup) : "", sameName.length ? T.sameName(sameName.join(", ")) : ""].filter(Boolean).join(" "));
    // JSON이 아닌 새 파일은 서버가 내용을 확인(선적서류 종류·B/L). 실패하면 이유를 보이고 내용 확인 없이 분류(저장 때 서버가 다시 확인)
    const toInspect = added.filter((e) => e.text === undefined);
    let inspectError = "";
    if (toInspect.length && shipperId) {
      const mine = ++round.current;
      setBusy("inspect");
      try {
        const res = await inspectReferenceUpload(
          shipperId,
          toInspect.map((e) => e.file),
          toInspect.map((e) => e.key),
        );
        if (!alive.current || mine !== round.current) return;
        const sha = new Map(res.files.map((f) => [f.name, f.sha256]));
        for (const e of toInspect) e.sha256 = sha.get(e.key) ?? "";
      } catch (error) {
        if (!alive.current || mine !== round.current) return;
        inspectError = failure(T.inspectFailed, error);
      } finally {
        if (alive.current && mine === round.current) setBusy("");
      }
    }
    await reclassify(next);
    if (inspectError && alive.current) setMessage(inspectError);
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

  /** [폴더 선택] 묶음의 B/L 지정: 그 묶음 파일 모두에 같은 값 */
  function setBundleBl(folder: string, value: string) {
    void reclassify(entries.map((e) => (e.view?.folder === folder ? { ...e, pick: { ...e.pick, bl: value } } : e)));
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
        sendable.map((e) => e.key),
        key,
      );
      if (!alive.current) return;
      // 새로 올린 것이 있으면 접수 목록 캐시를 새로 받아 화주설정 목록에 보이게(실패해도 저장 결과는 그대로)
      if ((result.saved ?? 0) > 0) void refreshDriveList(shipperId).catch(() => undefined);
      const byName = new Map(result.files.map((f) => [f.name, f]));
      setEntries((list) =>
        list.map((e) => {
          const v = byName.get(e.key);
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
        : busy === "inspect"
          ? T.inspecting
          : busy === "classify"
            ? T.classifying
            : message;
  const need = entries.filter((e) => e.status === "need_check").length;
  const statusText = (s: Status) => (s === "classified" ? T.auto : T.status[s] ?? s);
  const bad = (s: string) => s === "need_check" || s === "failed";
  // 배치 경로 미리보기 아래: 정상 파일은 공통 목적지 폴더별로, 확인 필요·실패·미처리는 '파일명: 원인' 한 줄로(보여 주기만)
  // 묶음 = 실제 폴더 경로(선적서류는 화주 폴더 / B/L, 참고자료는 모델·실적 폴더). 파일마다 서류 종류·실제 저장 경로를 같이 보인다
  // 선적서류는 B/L 폴더(화주 / 선적서류 / B/L)마다 한 묶음: 화주·B/L·파일 수·실제 저장 경로(12/11)
  type Placed = { name: string; kind: string; path: string; copy: string; state: string; evidence: string };
  type Group = { shipping: boolean; isNew: boolean; bl: string; note: string; blWhy: string; files: Placed[] };
  const isBlWhy = (x: string) => x.startsWith("B/L ") && !x.startsWith("B/L 폴더:");
  const groupMap = new Map<string, Group>();
  for (const e of entries) {
    const v = e.view;
    if (!v || e.status === "need_check" || e.status === "failed" || e.status === "skipped") continue; // 아래 '파일명: 원인' 줄에만
    for (const t of v.targets) {
      const shipping = v.group === "shipping";
      const folder = shipping && v.bl_folder ? v.bl_folder.split("/").join(" / ") : folderOf(t.path);
      const state = t.status === "planned" ? "" : T.status[t.status] ?? t.status;
      const g = groupMap.get(folder) ?? { shipping, isNew: false, bl: v.bl ?? "", note: v.place_note ?? "", blWhy: "", files: [] };
      // B/L 근거는 묶음에 한 번만 보이고 파일마다는 그 파일 근거(서류 종류)만
      if (shipping && !g.blWhy) g.blWhy = v.evidence.filter(isBlWhy).join(" / ");
      const own = shipping ? v.evidence.filter((x) => !x.startsWith("B/L ")) : v.evidence; // B/L·B/L 폴더 근거는 묶음 줄에
      g.isNew = g.isNew || (t.status === "planned" && Boolean(shipping ? v.bl_folder_new : t.new_folder));
      g.files.push({ name: e.key, kind: v.kind, path: t.path, copy: v.copy_name, state, evidence: own.join(" / ") });
      groupMap.set(folder, g);
    }
  }
  const groups = [...groupMap].map(([folder, g]) => ({ folder, ...g }));
  // 확인 필요: [폴더 선택] 묶음은 묶음마다 한 줄(B/L 하나 지정), 낱개 파일·실패·미처리는 파일마다
  const heldBundles = new Map<string, Entry[]>();
  const problems: Entry[] = [];
  for (const e of entries) {
    if (e.status === "need_check" && e.view?.folder) {
      const list = heldBundles.get(e.view.folder) ?? [];
      if (!list.length) problems.push(e); // 묶음의 첫 파일 자리에 한 줄
      list.push(e);
      heldBundles.set(e.view.folder, list);
    } else if (e.status === "need_check" || e.status === "failed" || e.status === "skipped") {
      problems.push(e);
    }
  }

  return (
    <div style={{ marginTop: space.xs }}>
      <Button small disabled={unsaved || !shipperId || busy === "preview" || busy === "save"} onClick={() => setOpen(!open)}>
        {open ? T.close : T.open}
      </Button>
      {open && !unsaved && (
        <fieldset disabled={busy === "preview" || busy === "save"} style={{ marginTop: space.xs }}>
          <legend>{T.legend}</legend>
          <p>{T.scope}</p>
          <p>{hasBasis ? (basis === "model" ? T.byModel : T.byRecord) : T.noBasis}</p>
          <p>{T.shipping}</p>
          <p>{T.unclear}</p>
          <p style={{ color: colors.muted, fontSize: font.sm }}>{T.steps}</p>
          <div>
            <label>
              {T.files}{" "}
              <input
                type="file"
                multiple
                accept=".json,.xlsx,.xls,.xlsm,.pdf,.png,.jpg,.jpeg"
                onChange={(event) => {
                  const picked = Array.from(event.target.files ?? []);
                  event.target.value = ""; // 같은 파일을 다시 골라도 onChange가 오게(중복은 목록에서 막음)
                  void addFiles(picked);
                }}
              />
            </label>
          </div>
          <div>
            <label>
              {T.folders}{" "}
              <input
                ref={folderInput}
                type="file"
                multiple
                data-testid="ref-folder-input"
                onChange={(event) => {
                  const picked = Array.from(event.target.files ?? []);
                  event.target.value = "";
                  void addFiles(picked);
                }}
              />
            </label>{" "}
            <span style={{ color: colors.muted, fontSize: font.sm }}>{T.foldersHint}</span>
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
                    data-name={e.key}
                    style={{ display: "flex", alignItems: "center", gap: space.xs, maxWidth: 640 }}
                  >
                    <span title={e.key} style={ELLIPSIS}>{e.key}</span>
                    <span data-role="status" style={{ flexShrink: 0, color: bad(e.status) ? colors.needCheck : colors.muted }}>
                      · {statusText(e.status)}
                    </span>
                    <Button small onClick={() => removeEntry(e.id)} aria-label={`${T.remove} ${e.key}`}>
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
                  <strong>
                    {g.shipping
                      ? T.shippingHead(g.folder.split(" / ")[0], g.bl, g.files.length, g.folder)
                      : `[${T.referenceGroup}] ${T.placeAt(g.folder)}`}
                    {g.isNew ? ` (${T.newFolder})` : ""}
                  </strong>{" "}
                  <Button small onClick={() => flip(setDetail, `g:${g.folder}`)}>
                    {detail.has(`g:${g.folder}`) ? T.hide : T.more}
                  </Button>
                  {g.shipping && (g.note || g.blWhy) && (
                    <div style={{ color: colors.muted }}>
                      {[g.note, detail.has(`g:${g.folder}`) && g.blWhy ? `${T.evidence}: ${g.blWhy}` : ""].filter(Boolean).join(" — ")}
                    </div>
                  )}
                  <div style={{ color: colors.muted }}>
                    {g.files.map((f) => `${f.name} · ${f.kind}${f.state ? ` (${f.state})` : ""}`).join(", ")}
                  </div>
                  {detail.has(`g:${g.folder}`) && (
                    <ul data-role="detail" style={{ margin: 0, paddingLeft: space.lg, color: colors.muted }}>
                      {g.files.map((f) => (
                        <li key={f.name}>
                          {f.name} · {f.kind} → {f.path.split("/").join(" / ")}
                          {f.copy !== f.name.split("/").pop() ? ` (${T.copyName(f.copy)})` : ""}
                          {f.evidence ? ` — ${T.evidence}: ${f.evidence}` : ""}
                        </li>
                      ))}
                    </ul>
                  )}
                </div>
              ))}
              {problems.map((e) => {
                const bundle = e.status === "need_check" && e.view?.folder ? heldBundles.get(e.view.folder) ?? [e] : null;
                const folder = e.view?.folder ?? "";
                return (
                  <div key={e.id} data-role="problem" style={{ marginBottom: space.xs }}>
                    <span style={{ color: colors.needCheck }}>
                      {bundle ? T.bundleLabel(folder, bundle.length) : e.key}: {shortReason(e)}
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
                        {bundle && <div>{T.bundleFiles}: {bundle.map((b) => b.key.slice(folder.length + 1)).join(", ")}</div>}
                      </div>
                    )}
                    {picking.has(e.id) && e.status === "need_check" && e.view?.group === "shipping" && (
                      <div data-role="pick-bl">
                        {T.pickBlTitle}:{" "}
                        {(e.view.bl_options ?? []).length > 0 && (
                          <label>
                            {T.pickBlSelect}{" "}
                            <select
                              value={e.pick.bl}
                              onChange={(ev) => (bundle ? setBundleBl(folder, ev.target.value) : setPick(e.id, "bl", ev.target.value))}
                            >
                              <option value="">{T.pickBlNone}</option>
                              {(e.view.bl_options ?? []).map((bl) => (
                                <option key={bl} value={bl}>{bl}</option>
                              ))}
                            </select>
                          </label>
                        )}{" "}
                        <label>
                          {T.pickBl}{" "}
                          <input
                            value={e.pick.bl}
                            onChange={(ev) => (bundle ? setBundleBl(folder, ev.target.value) : setPick(e.id, "bl", ev.target.value))}
                          />
                        </label>
                      </div>
                    )}
                    {picking.has(e.id) && e.status === "need_check" && e.view?.group !== "shipping" && (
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
                );
              })}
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
