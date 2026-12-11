"use client";
// 화주설정 › 접수 › [드라이브에서 서류 가져오기](12/11). 담당: JUJ
// 검역 리스트의 드라이브 가져오기를 그대로 쓴다(KHS/LSY 공개 API listSource·importSource, 판독·행 생성·처리완료 이동은 백엔드 reader):
// - 지금 화주 id로 '연결된 화주 폴더 › 선적서류' 안 접수 폴더 목록만 받는다(all=false, '모든 폴더 보기' 없음 → 다른 화주 폴더 안 보임).
//   백엔드는 선적서류를 못 찾으면 예전 공유 폴더 훑기로 넘어가므로, 이름이 '… › 선적서류 › …'인 건만 보이고 나머지는 이유를 보인다.
// - 버튼은 창만 연다. 폴더를 골라 → 대상·파일 수·처리완료 이동 안내 확인 → [가져오기 실행] 때만 가져온다.
// - 끝나면 성공·건너뜀·실패와 처리완료 이동 결과를 보이고 접수 목록 캐시를 새로 받는다(목록 화면이 UPDATED로 다시 읽음).
// - 연결 안 됨·확인 중·저장 안 한 설정이면 창을 열지 않고 이유를 보인다.
// - 목록이 비면 왜 비었는지(선적서류 비어 있음·처리완료에만 있음·폴더 밖 파일·지원 서류 없음)를 접수 영역이 이미 받은
//   화주 폴더 목록(items: 깊이·처리완료 표시)으로 구분한다. 드라이브를 다시 읽거나 화주 이름으로 찾지 않는다(12/11).
// - [서류 다운로드 받기](12/11): 폴더를 펼쳐 파일 옆 작은 체크로 고른 파일만 PC로(여러 개면 ZIP, JUJ /settings/…/intake-download).
//   가져올 폴더 선택(왼쪽 체크)과 따로이고, 행 생성·가져옴 표시·드라이브 이동·삭제를 하지 않는다.
import { useCallback, useEffect, useRef, useState } from "react";

import { refresh as refreshDriveList } from "@/components/settings/driveFolderCache";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { Modal } from "@/components/ui/Modal";
import { Notice } from "@/components/ui/StateBox";
import { colors, font, space } from "@/components/ui/tokens";
import { ApiError, saveBlob } from "@/lib/api/client";
import { importSource, listSource } from "@/lib/api/reader";
import {
  INTAKE_DOWNLOAD_MAX,
  prepareIntakeDownload,
  takeIntakeDownload,
  type DriveItem,
  type IntakeDownloadOut,
} from "@/lib/api/settings";
import { SETTINGS } from "@/lib/text/settings";
import type { ImportOut, ImportResult, SourceShipment } from "@/lib/types/reader";

const T = SETTINGS.driveImport;
const MAX = 20; // 검역 리스트 드라이브 가져오기와 같은 한 번 최대 개수
// 연결된 화주 폴더 › 선적서류 안 폴더의 이름 모양(백엔드 reader: '{화주} › 선적서류 › {경로}')
const OWN_LABEL = /^[^›]+ › 선적서류 › /;
const SHIP_DIR = "선적서류";
const DOC_KINDS = new Set<DriveItem["kind"]>(["pdf", "excel", "sheet", "image"]);
const SEP = "\u0000";

type Result = ImportResult & { archived?: string };

/** 오류를 사람이 읽을 이유로(로그인·구글 로그인·권한·드라이브·통신) */
export function explainImportError(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.status === 401) return T.errors.login;
    if (error.code === "google_login_required") return T.errors.google;
    if (error.status === 403 || error.code === "permission_denied") return T.errors.permission;
    if (error.code === "drive_off") return `${T.errors.drive} ${error.message}`;
    return error.message || T.errors.drive;
  }
  return T.errors.network;
}

export interface FolderFacts {
  /** 화주 폴더 바로 아래 '선적서류' 폴더가 목록에 있음 */
  shipDir: boolean;
  /** 선적서류 바로 아래 폴더 수 · 그중 서류(PDF·엑셀·시트·이미지)가 든 폴더 · 서류도 하위 폴더도 없는 폴더 */
  folders: number;
  withDocs: number;
  noDocs: number;
  /** 선적서류 바로 아래(폴더 밖) 파일 수 */
  loose: number;
  /** 처리완료 안 건별 폴더 수(새 접수 아님) */
  done: number;
}

/** 순수 함수: 접수 영역 items(깊이 순서, 폴더 바로 다음에 그 안 항목) → 선적서류 상태 요약. 이름을 못 보면 null */
export function folderFacts(items: DriveItem[], namesHidden: boolean): FolderFacts | null {
  if (namesHidden) return null;
  const squash = (s: string | null) => (s ?? "").replace(/\s+/g, "");
  const done = items.filter((i) => i.done && i.depth === 2 && i.kind === "folder").length;
  const fresh = items.filter((i) => !i.done);
  const at = fresh.findIndex((i) => i.depth === 1 && i.kind === "folder" && squash(i.name) === SHIP_DIR);
  const facts: FolderFacts = { shipDir: at >= 0, folders: 0, withDocs: 0, noDocs: 0, loose: 0, done };
  if (at < 0) return facts;
  const kids: DriveItem[] = [];
  for (let j = at + 1; j < fresh.length && fresh[j].depth > 1; j++) kids.push(fresh[j]);
  kids.forEach((k, j) => {
    if (k.depth !== 2) return;
    if (k.kind !== "folder") {
      facts.loose += 1;
      return;
    }
    facts.folders += 1;
    const inner: DriveItem[] = [];
    for (let m = j + 1; m < kids.length && kids[m].depth > 2; m++) inner.push(kids[m]);
    if (inner.some((x) => DOC_KINDS.has(x.kind))) facts.withDocs += 1;
    else if (!inner.some((x) => x.kind === "folder")) facts.noDocs += 1;
  });
  return facts;
}

/** 목록(가져올 폴더)과 화주 폴더 요약으로 안내 문구들. 비었을 때 왜 비었는지, 있을 때 참고할 것 */
export function emptyReasons(listed: SourceShipment[], facts: FolderFacts | null, truncated: boolean): string[] {
  const out: string[] = [];
  if (!facts) {
    if (!listed.length) out.push(T.empty, T.why.hidden);
    return out;
  }
  if (!facts.shipDir) return listed.length ? out : [T.noShipDir];
  if (!listed.length) {
    if (facts.folders === 0 && facts.loose === 0) out.push(T.why.shipDirEmpty);
    else if (facts.withDocs > 0) out.push(T.why.mismatch);
    else out.push(T.empty);
  } else if (listed.every((s) => s.imported)) {
    out.push(T.why.allImported);
  }
  if (facts.loose) out.push(T.why.looseFiles(facts.loose));
  if (facts.noDocs) out.push(T.why.noDocs(facts.noDocs));
  if (!listed.length && facts.done) out.push(T.why.doneOnly(facts.done));
  if (truncated) out.push(T.why.truncated);
  return out;
}

export function DriveImportButton({
  shipperId,
  label,
  linkState,
  unsaved = false,
  items = [],
  namesHidden = false,
  truncated = false,
}: {
  shipperId: string;
  /** 연결된 화주 폴더 이름(화면 표시용) */
  label: string;
  /** 접수 폴더 연결 상태: connected일 때만 연다. null = 아직 확인 중 */
  linkState: string | null;
  unsaved?: boolean;
  /** 접수 영역이 받은 화주 폴더 항목(목록이 빈 이유 구분용) */
  items?: DriveItem[];
  namesHidden?: boolean;
  truncated?: boolean;
}) {
  const [open, setOpen] = useState(false);
  const [why, setWhy] = useState("");
  // 화주가 바뀌면 창·이유를 닫는다(다른 화주 목록이 섞이지 않게)
  useEffect(() => {
    setOpen(false);
    setWhy("");
  }, [shipperId]);
  useEffect(() => {
    if (linkState === "connected") setWhy("");
  }, [linkState]);

  const click = () => {
    if (unsaved) return setWhy(T.notReady.unsaved);
    if (linkState !== "connected") return setWhy(T.notReady[linkState ?? "loading"] ?? T.notReady.none);
    setWhy("");
    setOpen(true);
  };

  return (
    <>
      <Button small onClick={click} disabled={!shipperId || open} data-testid="drive-import-open">
        {T.button}
      </Button>
      {why && (
        <span role="alert" data-testid="drive-import-why" style={{ flexBasis: "100%", color: colors.needCheck, fontSize: font.sm }}>
          {why}
        </span>
      )}
      {open && (
        <DriveImportDialog
          shipperId={shipperId}
          label={label}
          facts={folderFacts(items, namesHidden)}
          truncated={truncated}
          onClose={() => setOpen(false)}
        />
      )}
    </>
  );
}

type Dl =
  | { phase: "idle" }
  | { phase: "fetch"; n: number }
  | { phase: "save"; out: IntakeDownloadOut }
  | { phase: "done"; out: IntakeDownloadOut }
  | { phase: "error"; msg: string };

function DriveImportDialog({
  shipperId,
  label,
  facts,
  truncated,
  onClose,
}: {
  shipperId: string;
  label: string;
  facts: FolderFacts | null;
  truncated: boolean;
  onClose: () => void;
}) {
  const [list, setList] = useState<SourceShipment[] | null>(null);
  const [listNote, setListNote] = useState<string[]>([]); // 빈 목록·선적서류 없음·참고 안내
  const [error, setError] = useState("");
  const [picked, setPicked] = useState<Set<string>>(new Set());
  const [step, setStep] = useState<"pick" | "confirm" | "running" | "done">("pick");
  const [out, setOut] = useState<ImportOut | null>(null);
  const [refreshNote, setRefreshNote] = useState("");
  const [expanded, setExpanded] = useState<Set<string>>(new Set());
  const [dlPicked, setDlPicked] = useState<Set<string>>(new Set()); // `${폴더 key}\0${파일 ref}`
  const [dl, setDl] = useState<Dl>({ phase: "idle" });
  const alive = useRef(true);
  const running = useRef(false); // 중복 클릭 방지(상태 반영 전 두 번 눌러도 한 번만)
  const dlRunning = useRef(false);
  useEffect(() => {
    alive.current = true;
    return () => {
      alive.current = false;
    };
  }, []);

  const load = useCallback(() => {
    setList(null);
    setError("");
    setListNote([]);
    listSource("drive", shipperId, false, label)
      .then((res) => {
        if (!alive.current) return;
        const own = res.shipments.filter((s) => OWN_LABEL.test(s.label));
        setList(own);
        // 목록이 바뀌면 이제 없는 폴더·파일의 체크는 지운다
        const keys = new Set(own.flatMap((s) => [s.key, ...s.files.map((f) => s.key + SEP + f.ref)]));
        setPicked((p) => new Set([...p].filter((k) => keys.has(k))));
        setDlPicked((p) => new Set([...p].filter((k) => keys.has(k))));
        if (!res.ok) setListNote([res.reason || T.errors.drive]);
        else if (res.shipments.length > 0 && own.length === 0) setListNote([T.noShipDir]);
        else setListNote(emptyReasons(own, facts, truncated));
      })
      .catch((e: unknown) => {
        if (alive.current) setError(explainImportError(e));
      });
  }, [shipperId, label, facts, truncated]);
  // 처음 한 번만 읽는다(facts는 열 때 값으로 충분, 다시 읽기는 [목록 새로 보기])
  const first = useRef(load);
  useEffect(() => first.current(), []);

  const ships = list ?? [];
  const chosen = ships.filter((s) => picked.has(s.key));
  const fileCount = chosen.reduce((n, s) => n + s.files.length, 0);
  const notYet = ships.filter((s) => !s.imported).map((s) => s.key);
  const tooMany = picked.size > MAX;
  const busy = step === "running";
  const dlBusy = dl.phase === "fetch" || dl.phase === "save";
  const dlTooMany = dlPicked.size > INTAKE_DOWNLOAD_MAX;

  const flip = (set: (f: (p: Set<string>) => Set<string>) => void, key: string) =>
    set((p) => {
      const n = new Set(p);
      if (n.has(key)) n.delete(key);
      else n.add(key);
      return n;
    });
  const toggle = (key: string) => flip(setPicked, key);
  const folderDl = (s: SourceShipment, on: boolean) =>
    setDlPicked((p) => {
      const n = new Set(p);
      for (const f of s.files) {
        if (on) n.add(s.key + SEP + f.ref);
        else n.delete(s.key + SEP + f.ref);
      }
      return n;
    });

  const run = async () => {
    if (running.current || !chosen.length || tooMany) return;
    running.current = true;
    setStep("running");
    setError("");
    try {
      const res = await importSource(
        "drive",
        shipperId,
        chosen.map((s) => s.key),
        Object.fromEntries(chosen.map((s) => [s.key, s.label])),
      );
      if (!alive.current) return;
      setOut(res);
      setPicked(new Set());
      setStep("done");
      // 처리완료로 옮겨졌으니 접수 목록 캐시를 새로 받는다(목록 화면은 UPDATED 알림으로 다시 읽음)
      refreshDriveList(shipperId)
        .then(() => alive.current && setRefreshNote(T.listRefreshed))
        .catch(() => alive.current && setRefreshNote(T.listRefreshFailed));
      load();
    } catch (e) {
      if (!alive.current) return;
      setError(explainImportError(e));
      setStep("confirm");
    } finally {
      running.current = false;
    }
  };

  // PC 저장만: 가져오기·목록 갱신·처리완료 이동을 부르지 않는다
  const download = async () => {
    if (dlRunning.current || !dlPicked.size || dlTooMany) return;
    dlRunning.current = true;
    const files = [...dlPicked].map((k) => {
      const [key, ref] = k.split(SEP);
      return { key, ref };
    });
    setDl({ phase: "fetch", n: files.length });
    try {
      const res = await prepareIntakeDownload(shipperId, files);
      if (!alive.current) return;
      if (res.file_id) {
        setDl({ phase: "save", out: res });
        const blob = await takeIntakeDownload(shipperId, res.file_id);
        if (!alive.current) return;
        saveBlob(blob, res.filename);
      }
      setDl({ phase: "done", out: res });
    } catch (e) {
      if (alive.current) setDl({ phase: "error", msg: explainImportError(e) });
    } finally {
      dlRunning.current = false;
    }
  };

  const shortLabel = (s: SourceShipment) => s.label.replace(OWN_LABEL, "");
  const results = (out?.results ?? []) as Result[];
  const failed = results.filter((r) => r.status === "failed").length;
  const skipped = results.filter((r) => r.status === "skipped").length;

  return (
    <Modal
      title={T.title(label)}
      onClose={() => !busy && !dlBusy && onClose()}
      width={760}
      footer={
        <div style={{ display: "flex", gap: space.sm, flexWrap: "wrap", justifyContent: "flex-end" }}>
          {step === "pick" && (
            <>
              <Button
                small
                data-testid="drive-download-run"
                disabled={!dlPicked.size || dlTooMany || dlBusy}
                onClick={() => void download()}
              >
                {dlBusy ? (dl.phase === "save" ? T.dlSaving : T.dlFetching(dlPicked.size)) : T.dlButton(dlPicked.size)}
              </Button>
              <Button
                small
                data-testid="drive-import-next"
                disabled={!chosen.length || tooMany || dlBusy}
                onClick={() => setStep("confirm")}
              >
                {T.next(chosen.length)}
              </Button>
            </>
          )}
          {(step === "confirm" || step === "running") && (
            <>
              <Button small disabled={busy} onClick={() => setStep("pick")}>
                {T.back}
              </Button>
              <Button small data-testid="drive-import-run" disabled={busy || !chosen.length} onClick={() => void run()}>
                {busy ? T.running : T.run}
              </Button>
            </>
          )}
          <Button small disabled={busy || dlBusy} onClick={onClose}>
            {T.close}
          </Button>
        </div>
      }
    >
      <p style={{ margin: 0, fontSize: font.sm, color: colors.muted }}>{T.scope(label)}</p>
      <Notice tone="warn">{T.moveNotice}</Notice>
      {error && (
        <div role="alert" data-testid="drive-import-error" style={{ color: colors.mismatch, fontSize: font.sm, margin: `${space.xs}px 0` }}>
          {error}{" "}
          {step === "pick" && (
            <Button small onClick={load}>
              {T.reload}
            </Button>
          )}
        </div>
      )}

      {step === "confirm" || step === "running" ? (
        <div data-testid="drive-import-confirm" style={{ fontSize: font.sm }}>
          <strong>{T.confirmTitle}</strong>
          <p style={{ margin: `${space.xs}px 0` }}>{T.confirmBody(chosen.length, fileCount)}</p>
          <ul style={{ margin: 0, paddingLeft: space.lg }}>
            {chosen.map((s) => (
              <li key={s.key}>
                {shortLabel(s)} — {T.files(s.files.length)}
              </li>
            ))}
          </ul>
        </div>
      ) : (
        <>
          <div style={{ display: "flex", gap: space.sm, alignItems: "center", flexWrap: "wrap", margin: `${space.sm}px 0` }}>
            <Button small onClick={load} disabled={(list === null && !error) || dlBusy}>
              {T.reload}
            </Button>
            {ships.length > 0 && (
              <>
                <Button small onClick={() => setPicked(new Set(notYet.slice(0, MAX)))} disabled={!notYet.length}>
                  {T.pickAll(MAX)}
                </Button>
                {picked.size > 0 && (
                  <Button small onClick={() => setPicked(new Set())}>
                    {T.clear}
                  </Button>
                )}
                <span data-testid="drive-import-picked" style={{ fontSize: font.sm, color: tooMany ? colors.mismatch : colors.muted }}>
                  {tooMany ? T.max(MAX) : T.picked(chosen.length, fileCount)}
                </span>
              </>
            )}
          </div>
          {list === null && !error && <p style={{ color: colors.muted, fontSize: font.sm }}>{T.loading}</p>}
          {listNote.length > 0 && (
            <div data-testid="drive-import-note">
              <Notice tone={ships.length ? "info" : "warn"}>
                {listNote.map((n) => (
                  <div key={n}>{n}</div>
                ))}
              </Notice>
            </div>
          )}
          {ships.length > 0 && (
            <>
              <p style={{ margin: `0 0 ${space.xs}px`, fontSize: font.sm, color: colors.muted }}>{T.pickHelp}</p>
              <div style={{ maxHeight: 340, overflow: "auto", border: `1px solid ${colors.line}`, borderRadius: 8 }}>
                <table data-testid="drive-import-list" style={{ width: "100%", borderCollapse: "collapse", fontSize: font.sm }}>
                  <tbody>
                    {ships.map((s) => {
                      const isOpen = expanded.has(s.key);
                      const dlIn = s.files.filter((f) => dlPicked.has(s.key + SEP + f.ref)).length;
                      return (
                        <FolderRow
                          key={s.key}
                          s={s}
                          name={shortLabel(s)}
                          picked={picked.has(s.key)}
                          onPick={() => toggle(s.key)}
                          isOpen={isOpen}
                          onOpen={() => flip(setExpanded, s.key)}
                          dlIn={dlIn}
                          isDl={(ref) => dlPicked.has(s.key + SEP + ref)}
                          onDl={(ref) => flip(setDlPicked, s.key + SEP + ref)}
                          onDlAll={(on) => folderDl(s, on)}
                          dlDisabled={dlBusy}
                        />
                      );
                    })}
                  </tbody>
                </table>
              </div>
              <div
                data-testid="drive-download-picked"
                style={{ fontSize: font.sm, color: dlTooMany ? colors.mismatch : colors.muted, marginTop: space.xs }}
              >
                {dlTooMany ? T.dlMax(INTAKE_DOWNLOAD_MAX) : dlPicked.size ? `${T.dlPicked(dlPicked.size)} ${dlPicked.size > 1 ? T.dlZipNote : ""}` : T.dlNone}
              </div>
            </>
          )}
          <DownloadStatus dl={dl} />
        </>
      )}

      {out && (
        <div data-testid="drive-import-result" style={{ marginTop: space.md, fontSize: font.sm }}>
          <Notice tone={failed ? "warn" : "info"}>{T.done(results.length - skipped - failed, skipped, failed)}</Notice>
          {out.ai_note && <Notice tone="warn">{out.ai_note}</Notice>}
          <ul style={{ margin: 0, paddingLeft: space.lg, lineHeight: 1.7 }}>
            {results.map((r, i) => (
              <li key={`${r.label}-${i}`}>
                <strong>{r.label.replace(OWN_LABEL, "")}</strong> — {T.status[r.status] ?? r.status}
                {r.status !== "failed" && r.status !== "skipped" && ` · ${T.rows(r.bl_no, r.rows)}`}
                {r.status !== "failed" && ` · ${r.archived ? T.archived[r.archived] ?? T.notMoved : T.notMoved}`}
                {r.warnings.length > 0 && (
                  <span style={{ color: r.status === "failed" ? colors.mismatch : colors.muted }}> · {r.warnings.join(" / ")}</span>
                )}
              </li>
            ))}
          </ul>
          {refreshNote && <div style={{ color: colors.muted }}>{refreshNote}</div>}
        </div>
      )}
    </Modal>
  );
}

function FolderRow({
  s,
  name,
  picked,
  onPick,
  isOpen,
  onOpen,
  dlIn,
  isDl,
  onDl,
  onDlAll,
  dlDisabled,
}: {
  s: SourceShipment;
  name: string;
  picked: boolean;
  onPick: () => void;
  isOpen: boolean;
  onOpen: () => void;
  dlIn: number;
  isDl: (ref: string) => boolean;
  onDl: (ref: string) => void;
  onDlAll: (on: boolean) => void;
  dlDisabled: boolean;
}) {
  const small = { width: 12, height: 12, margin: 0 } as const;
  return (
    <>
      <tr data-key={s.key} style={{ borderTop: `1px solid ${colors.line}` }}>
        <td style={{ width: 28, padding: space.xs, verticalAlign: "top" }}>
          {/* 가져올 폴더 선택(가져오기 전용) */}
          <input type="checkbox" data-role="import-pick" checked={picked} onChange={onPick} aria-label={name} />
        </td>
        <td style={{ width: 24, padding: space.xs, verticalAlign: "top" }}>
          <button
            type="button"
            data-role="expand"
            onClick={onOpen}
            aria-expanded={isOpen}
            title={isOpen ? T.collapse : T.expand}
            aria-label={`${name} ${isOpen ? T.collapse : T.expand}`}
            style={{ border: "none", background: "none", cursor: "pointer", padding: 0, fontSize: font.sm }}
          >
            {isOpen ? "▾" : "▸"}
          </button>
        </td>
        <td style={{ padding: space.xs, wordBreak: "break-all", cursor: "pointer" }} onClick={onOpen}>
          <div style={{ fontWeight: 600 }}>{name}</div>
          {!isOpen && <div style={{ color: colors.muted }}>{s.files.map((f) => f.name).join(" · ")}</div>}
        </td>
        <td style={{ padding: space.xs, whiteSpace: "nowrap", color: colors.muted, verticalAlign: "top" }}>
          {T.files(s.files.length)}
          {dlIn > 0 && ` · ⬇ ${dlIn}`}
        </td>
        <td style={{ padding: space.xs, whiteSpace: "nowrap", textAlign: "right", verticalAlign: "top" }}>
          {s.imported ? (
            <Badge tone="ok">✓ {T.imported}</Badge>
          ) : s.imported_files > 0 ? (
            <Badge tone="edited">{T.partly(s.imported_files, s.files.length)}</Badge>
          ) : null}
        </td>
      </tr>
      {isOpen && (
        <tr data-files-of={s.key}>
          <td />
          <td />
          <td colSpan={3} style={{ padding: `0 ${space.xs}px ${space.xs}px` }}>
            <label style={{ display: "flex", gap: 6, alignItems: "center", fontSize: font.sm, color: colors.muted }}>
              <input
                type="checkbox"
                data-role="dl-all"
                style={small}
                disabled={dlDisabled}
                checked={dlIn === s.files.length && s.files.length > 0}
                onChange={(e) => onDlAll(e.target.checked)}
              />
              {T.dlFolderAll}
            </label>
            <ul style={{ listStyle: "none", margin: 0, paddingLeft: space.md }}>
              {s.files.map((f) => (
                <li key={f.ref} data-file={f.ref} style={{ display: "flex", gap: 6, alignItems: "center", lineHeight: 1.8 }}>
                  {/* PC로 받을 파일 선택(다운로드 전용) */}
                  <input
                    type="checkbox"
                    data-role="dl-pick"
                    style={small}
                    disabled={dlDisabled}
                    checked={isDl(f.ref)}
                    onChange={() => onDl(f.ref)}
                    aria-label={T.dlPick(f.name)}
                  />
                  <span style={{ wordBreak: "break-all" }}>{f.name}</span>
                </li>
              ))}
            </ul>
          </td>
        </tr>
      )}
    </>
  );
}

function DownloadStatus({ dl }: { dl: Dl }) {
  if (dl.phase === "idle") return null;
  const box = { marginTop: space.sm, fontSize: font.sm } as const;
  if (dl.phase === "error")
    return (
      <div role="alert" data-testid="drive-download-status" style={{ ...box, color: colors.mismatch }}>
        {dl.msg}
      </div>
    );
  if (dl.phase === "fetch" || dl.phase === "save")
    return (
      <div role="status" data-testid="drive-download-status" style={{ ...box, color: colors.muted }}>
        {dl.phase === "fetch" ? T.dlFetching(dl.n) : T.dlSaving}
      </div>
    );
  const o = dl.out;
  return (
    <div role="status" data-testid="drive-download-status" style={box}>
      <Notice tone={o.failed.length ? "warn" : "info"}>
        {o.file_id ? T.dlDone(o.files_ok, o.failed.length, o.filename) : T.dlNothing(o.failed.length)}
      </Notice>
      {o.failed.length > 0 && (
        <>
          <strong>{T.dlFailedTitle}</strong>
          <ul style={{ margin: 0, paddingLeft: space.lg }}>
            {o.failed.map((f, i) => (
              <li key={`${f.name}-${i}`}>
                {f.name} — {f.reason}
              </li>
            ))}
          </ul>
        </>
      )}
    </div>
  );
}
