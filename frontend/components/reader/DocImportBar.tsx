"use client";
// 검역 신고 리스트 › ① 전체 등록 사항 맨 위 '서류 불러오기' 줄(12/06 탭 간소화). 동작은 그대로.
// 12/11 LSY: 드라이브 버튼 = 선적서류 폴더 통째로(안 가져온 것만, 가져온 폴더는 처리완료로 옮겨짐), 폴더 고르기·수입신고서·성적서는 ⋯ 메뉴. 12/07 LSY 간소화(PM 위임): [⇪ 내 PC에서 올리기 ▾](선적서류 / 수입신고서·성적서) · [드라이브 아이콘 + 드라이브에서 가져오기](접수 폴더 → 수입신고서·성적서 → 품목코드 차례로)
// · [⋯](처음부터 다시 · 유니패스 모델 연결 · 드라이브에서 하나씩 고르기) · [⟳ 새로고침]. 선적 건 카드(접힘)는 그대로. 담당: KHS · LSY
import { useCallback, useEffect, useRef, useState } from "react";
import type { ReactNode } from "react";

import { ShipmentCards } from "@/components/reader/ShipmentCards";
import { SourcePicker } from "@/components/reader/SourcePicker";
import { UploadDialog } from "@/components/reader/UploadDialog";
import { DriveProgress } from "@/components/registry/DriveProgress";
import { useRegistryImport } from "@/components/registry/RegistryImport";
import { pillPrimary, pillSecondary } from "@/components/review/listUi";
import { notifyListChanged, onFirstImport } from "@/components/review/useListSteps";
import { Card } from "@/components/ui/Card";
import { ErrorLine, Notice } from "@/components/ui/StateBox";
import { colors, font, space } from "@/components/ui/tokens";
import { getShipments, refreshHistory } from "@/lib/api/history";
import { importSource, listSource, scanInbox } from "@/lib/api/reader";
import { getFirstSetup, getShipper } from "@/lib/api/settings";
import { SETTINGS } from "@/lib/text/settings";
import { T } from "@/lib/text/common";
import { HOME } from "@/lib/text/home";
import { CARDS } from "@/lib/text/reader";
import type { Shipment } from "@/lib/types/reader";

const B = HOME.importBar;
const U = HOME.upload;

export function DocImportBar({
  shipperId,
  shipperName,
  reloadKey,
  onChanged,
  onOpenReview,
  onImported,
}: {
  shipperId: string;
  shipperName: string;
  reloadKey: number;
  /** 서류를 올리거나 가져온 뒤(표·판단을 다시 읽게) */
  onChanged: () => void;
  /** 서류 대조 서랍 열기(행 id가 있으면 그 행) */
  onOpenReview: (rowId?: string) => void;
  /** 드라이브 가져오기가 모두 끝남 → 화면이 다시 판단하게(12/07) */
  onImported?: () => void;
}) {
  const [ships, setShips] = useState<Shipment[] | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [open, setOpen] = useState(false);
  const [folderId, setFolderId] = useState<string | undefined>(undefined);
  const [busy, setBusy] = useState<"" | "inbox" | "refresh">("");
  const [inboxOn, setInboxOn] = useState(false);
  const [note, setNote] = useState("");
  const [picker, setPicker] = useState(false); // 드라이브에서 하나씩 고르기(⋯ 메뉴)
  // AI로 화주 설정하기 → [저장] 뒤 첫 선적서류 자동 가져오기 진행(화주 설정 창이 알림, 12/12 HS)
  const [firstNote, setFirstNote] = useState<{ busy: boolean; warn: boolean; text: string } | null>(null);

  const load = useCallback(() => {
    if (!shipperId) return;
    getShipments(shipperId).then(setShips).catch(setError);
  }, [shipperId]);
  useEffect(() => {
    setShips(null);
    load();
  }, [load, reloadKey]);
  useEffect(() => {
    if (!shipperId) return;
    getShipper(shipperId)
      .then((d) => setInboxOn(Boolean(d.settings.inbox)))
      .catch(() => setInboxOn(false));
  }, [shipperId]);
  // 서버 기록으로도 본다: 화주 설정을 저장한 뒤 이 화면으로 왔거나(알림을 놓침) 다른 창에서 저장했어도 '가져오는 중'이 보이고,
  // 끝나면 표를 다시 읽는다(4초마다 확인, 12/12 HS "다시 만들었는데 안 뜨잖아")
  useEffect(() => {
    if (!shipperId) return;
    let alive = true;
    let waiting = false;
    let tries = 0;
    let timer = 0;
    const check = () => {
      getFirstSetup(shipperId)
        .then((d) => {
          if (!alive || !d.ai_flow) return;
          if (d.importing) {
            waiting = true;
            setFirstNote({ busy: true, warn: false, text: SETTINGS.first.importing });
            timer = window.setTimeout(check, 4000);
          } else if (waiting && d.imported) {
            waiting = false;
            const r = d.imported;
            setFirstNote({ busy: false, warn: false, text: SETTINGS.first.imported(r.bl_no, r.rows, r.archived === "moved") });
            changedRef.current();
            importedRef.current?.();
          } else if (waiting && tries++ < 45) {
            timer = window.setTimeout(check, 4000); // 시작 알림 직후 서버 기록이 아직이면 조금 더 기다린다(최대 3분)
          }
        })
        .catch(() => undefined); // 못 읽어도 이 화면 동작은 그대로
    };
    check();
    // 화주 설정 창이 '가져오기 시작'을 알리면 서버 기록 확인을 다시 시작한다(끝날 때까지 4초마다)
    const off = onFirstImport((e) => {
      if (e.shipperId !== shipperId || e.state !== "start") return;
      window.clearTimeout(timer);
      waiting = true;
      tries = 0;
      timer = window.setTimeout(check, 4000);
    });
    return () => {
      alive = false;
      window.clearTimeout(timer);
      off();
    };
  }, [shipperId]);

  const changed = () => {
    load();
    notifyListChanged();
    onChanged();
  };
  const changedRef = useRef(changed);
  changedRef.current = changed;
  const importedRef = useRef(onImported);
  importedRef.current = onImported;
  useEffect(() => {
    setFirstNote(null);
    return onFirstImport((e) => {
      if (e.shipperId !== shipperId) return;
      setFirstNote({ busy: e.state === "start", warn: e.state === "failed", text: e.text });
      if (e.state === "done") {
        changedRef.current(); // 표·단계·선적 건 카드를 다시 읽는다
        importedRef.current?.();
      }
    });
  }, [shipperId]);
  const scan = async () => {
    setBusy("inbox");
    try {
      const out = await scanInbox(shipperId);
      const msg = out.ok ? U.inboxDone(out.imported.length) : out.reason;
      setNote((prev) => (prev ? `${prev} · ${msg}` : msg)); // 선적서류 결과 뒤에 이어 붙임
      changed();
    } catch (e) {
      setError(e);
    } finally {
      setBusy("");
    }
  };
  const refresh = async () => {
    setBusy("refresh");
    try {
      const out = await refreshHistory(shipperId);
      setNote(HOME.refreshDone(out.rows, out.bls));
      changed();
    } catch (e) {
      setError(e);
    } finally {
      setBusy("");
    }
  };
  const reg = useRegistryImport({ shipperId, shipperName, onChanged: () => changed() });
  // 드라이브 한 번에: 접수 폴더(inbox 켜진 화주만) → 수입신고서·성적서 → 선적서류 수입신고서(품목코드), 12/07
  const [driveDone, setDriveDone] = useState(false);
  const [shipProg, setShipProg] = useState<{ done: number; total: number } | null>(null);
  // 1단계 선적서류: 기능1 '드라이브 선적서류 폴더'에서 아직 안 가져온 폴더를 모두 가져온다(화주 설정과 상관없이 A·B 똑같이, 12/07).
  // 같은 파일은 백엔드가 다시 가져오지 않는다. 접수 폴더 자동 처리(inbox)가 켜진 화주는 그것도 이어서.
  const fromShipFolders = async () => {
    setBusy("inbox");
    try {
      const list = await listSource("drive", shipperId, false, shipperName);
      const todo = list.shipments.filter((x) => !x.imported);
      if (!list.ok || todo.length === 0) {
        setNote(list.ok ? B.shipNone : `${B.shipFail} ${list.reason}`);
        return;
      }
      // 폴더 하나씩 가져와서 진행 바에 n/m을 보인다(12/07)
      let got = 0;
      let failed = 0;
      for (const [i, x] of todo.entries()) {
        setShipProg({ done: i, total: todo.length });
        try {
          const res = await importSource("drive", shipperId, [x.key], { [x.key]: x.label });
          got += res.results.filter((r) => r.status === "imported" || r.status === "added").length;
          failed += res.ok ? res.results.filter((r) => r.status === "failed").length : 1;
        } catch {
          failed += 1;
        }
      }
      setNote(B.shipDone(got, failed));
      changed();
    } catch (e) {
      setError(e);
    } finally {
      setShipProg(null);
      setBusy("");
    }
  };
  const fromDriveAll = async () => {
    setDriveDone(false);
    setNote("");
    await fromShipFolders();
    if (inboxOn) await scan();
    // 수입신고서·성적서는 매번 읽지 않는다(12/11 LSY: 처음 한 번·새로 생겼을 때만 ⋯ 메뉴, 선적서류 한 건 4분)
    setDriveDone(true); // 끝나면 '다 됐어요'(기다리지 않게, 12/07). 판단 다시 하기는 onImported
    onImported?.();
  };
  const openUpload = (fid?: string) => {
    setFolderId(fid);
    setOpen(true);
  };
  const todo = ships?.filter((s) => s.next !== "done") ?? [];
  const summary = { cursor: "pointer", color: colors.primary, fontSize: font.sm, fontWeight: 600, marginTop: space.sm } as const;

  return (
    <Card>
      <div style={{ display: "flex", alignItems: "center", gap: space.md, flexWrap: "wrap" }}>
        <strong style={{ fontSize: font.md }}>{B.title}</strong>
        {/* [⇪ 내 PC에서 올리기 ▾] 버튼은 뺐다(12/12 HS: 화주설정 쪽 기능과 겹침). 선적 건 카드의 [서류 더 올리기]·드라이브에서 하나씩 고르기의 PC 올리기는 그대로 */}
        <button
          type="button"
          style={pillSecondary}
          disabled={!shipperId || busy !== "" || reg.busy}
          onClick={() => void fromDriveAll()}
          title={B.driveHint}
        >
          <DriveIcon /> {busy === "inbox" || reg.busy ? B.driveBusy : B.drive}
        </button>
        <Menu label="⋯" disabled={!shipperId || busy !== "" || reg.busy} title={B.moreHint}>
          <MenuItem onClick={() => void reg.fromDrive()}>{B.again}</MenuItem>
          <MenuItem onClick={() => setPicker((v) => !v)}>{picker ? B.pickClose : B.pick}</MenuItem>
          <MenuItem onClick={reg.fromRounds}>{B.rounds}</MenuItem>
        </Menu>
        <button type="button" style={{ ...pillSecondary, marginLeft: "auto" }} disabled={!shipperId || busy !== ""} onClick={refresh}>
          ⟳ {busy === "refresh" ? T.loading : B.refresh}
        </button>
      </div>
      <DriveProgress
        shipperId={shipperId}
        steps={[
          { key: "inbox", label: B.progress.steps.inbox },
          { key: "decl", label: B.progress.steps.decl },
        ]}
        // 품목코드 읽기는 따로 단계로 보이지 않고 '수입신고서' 단계 안 진행 바로만(12/07)
        current={busy === "inbox" ? "inbox" : reg.phase === "codes" ? "decl" : reg.phase}
        done={driveDone && busy === "" && !reg.busy}
        local={busy === "inbox" ? shipProg : null}
        onClose={() => setDriveDone(false)}
      />
      {note && <Notice>{note}</Notice>}
      {firstNote && <Notice tone={firstNote.warn ? "warn" : "info"}>{firstNote.busy ? `⏳ ${firstNote.text}` : firstNote.text}</Notice>}
      {reg.messages}
      {error !== null && <ErrorLine error={error} onRetry={load} />}
      {picker && <SourcePicker shipperId={shipperId} shipperName={shipperName} onUploadPc={() => openUpload()} onImported={changed} driveOnly />}
      {ships && ships.length > 0 && (
        <details>
          <summary style={summary}>
            {B.cards(ships.length, todo.length)}
            {todo[0] ? ` · ${CARDS.next[todo[0].next]}` : ""}
          </summary>
          <ShipmentCards
            shipments={ships}
            shipperId={shipperId}
            onChanged={(msg) => {
              setNote(msg);
              changed();
            }}
            onAddMore={(fid) => openUpload(fid)}
            onGo={(_where, rowId) => onOpenReview(rowId)}
          />
        </details>
      )}

      {reg.dialog}
      {open && (
        <UploadDialog
          shipperId={shipperId}
          shipperName={shipperName}
          folderId={folderId}
          onClose={() => setOpen(false)}
          onUploaded={(ids) => {
            changed();
            if (ids[0]) onOpenReview(ids[0]);
          }}
        />
      )}
    </Card>
  );
}

// 작은 펼침 메뉴(버튼처럼 보이는 summary). 항목을 누르면 닫힌다(12/07 LSY)
function Menu({ label, primary, disabled, title, children }: { label: ReactNode; primary?: boolean; disabled?: boolean; title?: string; children: ReactNode }) {
  // 12/07 LSY: 버튼을 다시 누르거나 바깥을 누르면 닫힘, 항목을 누르면 닫힘
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const away = (e: MouseEvent) => {
      if (!ref.current?.contains(e.target as Node)) setOpen(false);
    };
    document.addEventListener("mousedown", away);
    return () => document.removeEventListener("mousedown", away);
  }, [open]);
  const base = primary ? pillPrimary : pillSecondary;
  return (
    <div ref={ref} style={{ position: "relative" }}>
      <button
        type="button"
        title={title}
        aria-expanded={open}
        disabled={disabled}
        onClick={() => setOpen((v) => !v)}
        style={{ ...base, cursor: disabled ? "not-allowed" : "pointer", opacity: disabled ? 0.5 : 1 }}
      >
        {label}
      </button>
      {open && (
        <div
          onClick={(e) => {
            if ((e.target as HTMLElement).closest("[data-menu-item]")) setOpen(false);
          }}
          style={{ position: "absolute", left: 0, top: "calc(100% + 4px)", zIndex: 20, display: "flex", flexDirection: "column", gap: 2, background: colors.bg, padding: 6, borderRadius: 10, border: `1px solid ${colors.border}`, boxShadow: "0 6px 16px rgba(0,0,0,.12)", whiteSpace: "nowrap", minWidth: 220 }}
        >
          {children}
        </div>
      )}
    </div>
  );
}

function MenuItem({ onClick, children }: { onClick: () => void; children: ReactNode }) {
  return (
    <button type="button" data-menu-item onClick={onClick} style={{ textAlign: "left", border: "none", background: "none", padding: "8px 10px", borderRadius: 6, cursor: "pointer", fontSize: font.md, color: colors.text }}>
      {children}
    </button>
  );
}

/** 드라이브 모양 아이콘(삼각형 세 조각, 한 색) — 글자 색을 따른다 (12/07) */
function DriveIcon() {
  return (
    <svg width="14" height="14" viewBox="0 0 24 24" aria-hidden="true" style={{ verticalAlign: "-2px" }} fill="currentColor">
      <path d="M8.2 2h7.6l7.4 12.8h-7.6z" />
      <path d="M7.3 3.6 11.1 10.2 4.6 21.4.8 14.8z" />
      <path d="M6.4 22l3.8-6.6h13l-3.8 6.6z" />
    </svg>
  );
}
