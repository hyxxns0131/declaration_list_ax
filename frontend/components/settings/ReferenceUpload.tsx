"use client";
// 화주설정 '자료 폴더 정리': PC에서 고른 파일·폴더의 사본을 연결된 화주 폴더 안 목적지에 둔다. 담당: JUJ
// 단순 사본 저장(12/11 HS): 파일·폴더 선택 위에 목적지 체크 2개(현품사진 및 한글표시 사항 / 선적서류, 하나만)를 늘 보이고,
// 고른 목적지를 지금 고른 모든 파일·폴더에 똑같이 적용한다. 폴더는 이름·하위 구조 그대로, 낱개 파일은 목적지 바로 아래.
// 파일 내용 자동 분류·B/L·모델·실적번호·승인일·다른 화주 실적 검사로 목적지를 바꾸거나 막지 않는다(파일별 위치 체크·지정 없음).
// 순서: 목적지 → 파일·폴더 선택 → 배치 경로 미리보기(Drive 읽기만) → [사본 저장](이때만 업로드).
// 목적지·파일이 바뀌면 미리보기를 거둔다. 같은 이름·같은 내용은 다시 올리지 않고, 같은 이름·다른 내용은 덮어쓰지 않고 충돌로 보인다.
// 내용 비교용 sha256은 브라우저에서 계산한다(파일 내용을 미리 서버로 보내지 않음). 진행 개수는 서버가 실제로 처리한 수만.
import { useEffect, useRef, useState } from "react";

import { refresh as refreshDriveList } from "@/components/settings/driveFolderCache";

import { Button } from "@/components/ui/Button";
import { colors, font, space } from "@/components/ui/tokens";
import {
  getReferenceUploadProgress,
  previewReferenceUpload,
  saveReferenceUpload,
  type ReferenceDest,
  type ReferenceFileStatus,
  type ReferenceFileView,
  type ReferenceItem,
  type ReferencePlan,
  type ReferenceProgress,
} from "@/lib/api/settings";
import { ApiError } from "@/lib/api/client";
import { SETTINGS } from "@/lib/text/settings";

const T = SETTINGS.referenceUpload;
const C = T.copy;
const POLL_MS = 400;

type Status = ReferenceFileStatus | "selected";
interface Entry {
  id: string;
  key: string; // 고른 이름: 폴더 선택이면 '폴더/…/파일' 경로, 아니면 파일 이름(서버로 가는 이름)
  file: File;
  sha256: string; // 브라우저에서 계산한 내용 해시(같은 이름 파일과 같은 내용인지 비교)
  status: Status;
  view: ReferenceFileView | null;
}

const DONE: Status[] = ["saved", "already"];
const relPath = (f: File) => (f.webkitRelativePath || f.name).replace(/\\/g, "/");
const fileId = (f: File) => `${relPath(f)}|${f.size}|${f.lastModified}`;
const isDone = (e: Entry) => DONE.includes(e.status);
const DESTS: ReferenceDest[] = ["product", "shipping"];

async function sha256(file: File): Promise<string> {
  const digest = await crypto.subtle.digest("SHA-256", await file.arrayBuffer());
  return Array.from(new Uint8Array(digest), (b) => b.toString(16).padStart(2, "0")).join("");
}

function toItem(e: Entry, send: boolean): ReferenceItem {
  return { name: e.key, models: [], record: "", send, sha256: e.sha256 };
}

/** 어느 단계에서 왜 실패했는지. 404(API 없음)·형식 검증 422는 백엔드가 이 화면보다 옛 버전일 때 난다(12/10 재현) */
function failure(step: string, error: unknown): string {
  const why = error instanceof Error ? error.message : T.failed;
  const old = error instanceof ApiError && (error.status === 404 || error.code === "invalid_input");
  return `${step}: ${why}${old ? ` ${T.serverMismatch}` : ""}`;
}

export function ReferenceUpload({ shipperId, unsaved }: {
  shipperId: string;
  basis?: string; // 예전 자동 분류용(단순 사본에서는 쓰지 않음)
  unsaved: boolean;
}) {
  const [open, setOpen] = useState(false);
  const [dest, setDest] = useState<ReferenceDest | "">("");
  const [entries, setEntries] = useState<Entry[]>([]);
  const [plan, setPlan] = useState<ReferencePlan | null>(null);
  const [notice, setNotice] = useState("");
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState<"" | "hash" | "preview" | "save">("");
  const [progress, setProgress] = useState<ReferenceProgress | null>(null);
  const [lastRun, setLastRun] = useState<ReferencePlan | null>(null);
  const alive = useRef(true);
  const folderInput = useRef<HTMLInputElement | null>(null);
  // [폴더 선택]: 표준 속성이 아니라 JSX 타입에 없어 직접 붙인다(Chrome·Edge 지원, 하위 폴더 파일까지 경로와 함께 옴)
  useEffect(() => {
    folderInput.current?.setAttribute("webkitdirectory", "");
  });
  useEffect(() => {
    alive.current = true;
    return () => {
      alive.current = false;
    };
  }, []);
  // 화주가 바뀌면 고른 파일·결과를 비운다(다른 화주 폴더에 두지 않게)
  useEffect(() => {
    setEntries([]);
    setPlan(null);
    setLastRun(null);
    setNotice("");
    setMessage("");
    setDest("");
  }, [shipperId]);

  const pending = entries.filter((e) => !isDone(e));
  const sendable = entries.filter((e) => e.status === "planned");
  const retryable = entries.some((e) => e.status === "failed" || e.status === "skipped");

  /** 목적지·파일이 바뀌면 미리보기를 거둔다(다시 확인하게) */
  function invalidate(list: Entry[], why: string) {
    if (plan) setMessage(why);
    setPlan(null);
    setEntries(list.map((e) => (isDone(e) ? e : { ...e, status: "selected", view: null })));
  }

  function chooseDest(next: ReferenceDest, checked: boolean) {
    const value = checked ? next : "";
    if (value === dest) return;
    setDest(value);
    setLastRun(null);
    // 목적지가 바뀌면 지난 저장 결과(다른 목적지 기준)도 처음부터 다시 확인
    invalidate(entries.map((e) => ({ ...e, status: "selected", view: null })), C.destChanged);
  }

  async function addFiles(picked: File[]) {
    const next = [...entries];
    let dup = 0;
    const sameName: string[] = [];
    const added: Entry[] = [];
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
      const entry: Entry = { id, key, file, sha256: "", status: "selected", view: null };
      next.push(entry);
      added.push(entry);
    }
    setLastRun(null);
    setNotice([dup ? T.duplicate(dup) : "", sameName.length ? T.sameName(sameName.join(", ")) : ""].filter(Boolean).join(" "));
    setBusy("hash");
    try {
      for (const e of added) e.sha256 = await sha256(e.file).catch(() => "");
    } finally {
      if (alive.current) setBusy("");
    }
    if (alive.current) invalidate(next, T.stale);
  }

  function removeEntry(id: string) {
    invalidate(entries.filter((e) => e.id !== id), T.stale);
  }

  function clearAll() {
    setEntries([]);
    setPlan(null);
    setLastRun(null);
    setNotice("");
    setMessage("");
  }

  function merge(list: Entry[], result: ReferencePlan): Entry[] {
    const byName = new Map(result.files.map((f) => [f.name, f]));
    return list.map((e) => {
      const v = byName.get(e.key);
      if (!v || isDone(e)) return e;
      return { ...e, view: v, status: v.status === "need_check" ? "need_check" : "planned" };
    });
  }

  async function preview() {
    if (busy || !shipperId || unsaved || !dest || !pending.length) return;
    setBusy("preview");
    setMessage("");
    try {
      const result = await previewReferenceUpload(shipperId, entries.map((e) => toItem(e, !isDone(e))), dest);
      if (!alive.current) return;
      setPlan(result);
      const next = merge(entries, result);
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
    if (busy || !shipperId || unsaved || !dest || !plan || !sendable.length) return;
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
        dest,
      );
      if (!alive.current) return;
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
      setPlan(null); // 저장 요청 자체가 실패(목적지·Drive 상태 바뀜 등): 다시 미리보기하게
      setEntries((list) => list.map((e) => (e.status === "planned" ? { ...e, status: "selected" } : e)));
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
        : busy === "hash"
          ? C.hashing
          : message;
  const statusText = (e: Entry) =>
    e.view && e.status !== "saved" && e.status !== "failed" && e.status !== "skipped"
      ? C.state[e.view.copy_state ?? "planned"] ?? T.status[e.status]
      : (e.status === "selected" ? C.state.selected : T.status[e.status]) ?? e.status;
  const bad = (s: Status) => s === "need_check" || s === "failed";
  // 미리보기: 최종 폴더 경로별로 파일(이름·상태)
  const folderMap = new Map<string, { name: string; state: string }[]>();
  let planned = 0;
  let already = 0;
  for (const e of entries) {
    const v = e.view;
    if (!v || !v.targets.length || e.status === "need_check") continue;
    const path = v.targets[0].path;
    const folder = path.split("/").slice(0, -1).join(" / ");
    const state = v.copy_state ?? "planned";
    if (state === "already") already += 1;
    else planned += 1;
    folderMap.set(folder, [...(folderMap.get(folder) ?? []), { name: path.split("/").pop() ?? e.key, state }]);
  }
  const problems = entries.filter((e) => e.status === "need_check" || e.status === "failed" || e.status === "skipped");
  const conflicts = entries.filter((e) => e.view?.copy_state === "conflict" && e.status === "need_check").length;

  return (
    <div style={{ marginTop: space.xs }}>
      <Button small disabled={unsaved || !shipperId || busy === "preview" || busy === "save"} onClick={() => setOpen(!open)}>
        {open ? T.close : T.open}
      </Button>
      {open && !unsaved && (
        <fieldset disabled={busy === "preview" || busy === "save"} style={{ marginTop: space.xs }}>
          <legend>{C.legend}</legend>
          <p>{C.scope}</p>
          <p style={{ color: colors.muted, fontSize: font.sm }}>{C.noJudge}</p>
          <div data-testid="ref-dest" style={{ margin: `${space.xs}px 0` }}>
            <strong>{C.destTitle}</strong>{" "}
            {DESTS.map((d) => (
              <label key={d} style={{ marginRight: space.md }}>
                <input
                  type="checkbox"
                  data-dest={d}
                  checked={dest === d}
                  onChange={(ev) => chooseDest(d, ev.target.checked)}
                />{" "}
                {d === "product" ? C.destProduct : C.destShipping}
              </label>
            ))}
            {!dest && <div style={{ color: colors.needCheck, fontSize: font.sm }}>{C.destNeeded}</div>}
          </div>
          <div>
            <label>
              {T.files}{" "}
              <input
                type="file"
                multiple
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
            </label>
          </div>
          {notice && <p role="note" style={{ color: colors.needCheck, fontSize: font.sm }}>{notice}</p>}
          {entries.length > 0 && (
            <div style={{ margin: `${space.xs}px 0` }}>
              <strong data-testid="ref-summary">{T.selected(entries.length)}</strong>{" "}
              <Button small onClick={clearAll}>{T.clear}</Button>
              <ul aria-label={T.fileList} style={{ listStyle: "none", margin: `${space.xs}px 0`, padding: 0, fontSize: font.md }}>
                {entries.map((e) => (
                  <li key={e.id} data-name={e.key} style={{ display: "flex", alignItems: "center", gap: space.xs, maxWidth: 720 }}>
                    <span title={e.key} style={{ minWidth: 0, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
                      {e.key}
                    </span>
                    <span data-role="status" style={{ flexShrink: 0, color: bad(e.status) ? colors.needCheck : colors.muted }}>
                      · {statusText(e)}
                    </span>
                    <Button small onClick={() => removeEntry(e.id)} aria-label={`${T.remove} ${e.key}`}>
                      {T.remove}
                    </Button>
                  </li>
                ))}
              </ul>
            </div>
          )}
          <Button small disabled={!dest || !pending.length || busy !== ""} onClick={() => void preview()}>
            {retryable && !plan ? T.retry : T.preview}
          </Button>{" "}
          {plan && sendable.length > 0 && (
            <Button small disabled={busy !== ""} onClick={() => void save()}>
              {T.save(sendable.length, sendable.length)}
            </Button>
          )}
          {plan && (
            <div data-testid="ref-explain" style={{ fontSize: font.sm, margin: `${space.xs}px 0` }}>
              <strong data-role="dest-head">{C.head(plan.dest_path ?? "", plan.file_count)}</strong>
              <div style={{ color: colors.muted }}>{C.counts(planned, already, conflicts)}</div>
              {[...folderMap].map(([folder, files]) => (
                <div key={folder} data-role="group" style={{ marginTop: space.xs }}>
                  <div>{folder}</div>
                  <ul style={{ margin: 0, paddingLeft: space.lg, color: colors.muted }}>
                    {files.map((f) => (
                      <li key={f.name}>
                        {folder} / {f.name} — {C.state[f.state] ?? f.state}
                      </li>
                    ))}
                  </ul>
                </div>
              ))}
            </div>
          )}
          {problems.length > 0 && (
            <div data-testid="ref-problems" style={{ fontSize: font.sm, margin: `${space.xs}px 0` }}>
              {problems.map((e) => (
                <div key={e.id} data-role="problem" style={{ color: colors.needCheck }}>
                  {e.key}: {e.view?.copy_state === "conflict" ? `${C.state.conflict} — ` : ""}
                  {e.view?.reason || T.status[e.status]}
                  {e.view?.copy_state === "conflict" && <div style={{ color: colors.muted }}>{C.conflictNote}</div>}
                </div>
              ))}
            </div>
          )}
          {lastRun && (
            <div data-testid="ref-result">
              <strong>
                {T.resultJobs(lastRun.saved ?? 0, lastRun.already ?? 0, lastRun.failed ?? 0, lastRun.skipped ?? 0)}
                {lastRun.conflicts ? C.resultConflicts(lastRun.conflicts) : ""}
              </strong>
              {lastRun.dest_path && <div>{C.head(lastRun.dest_path, lastRun.file_count)}</div>}
            </div>
          )}
          <div role="status">{statusLine}</div>
        </fieldset>
      )}
    </div>
  );
}
