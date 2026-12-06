"use client";
// 검역 신고 리스트 › ① 전체 등록 사항 맨 위 '서류 불러오기' 줄(12/06 탭 간소화). 예전 화면의 버튼을 한 줄로 옮겼다. 동작은 그대로.
// 선적서류: 내 PC 올리기(UploadDialog) · 드라이브 접수 폴더(화주 설정 inbox 켜진 화주만) · 구글 드라이브/DB에서 고르기(SourcePicker, 접힘)
// 수입신고서·성적서: 드라이브에서 가져오기 · 다른 가져오기 ▾ · 올리기(RegistryImport, 예전 탭 2)
// 새로고침(유니패스·서류 대조), 선적 건 카드(접힘, 카드의 [대조 결과 보기]는 서류 대조 서랍을 연다). 담당: KHS
import { useCallback, useEffect, useState } from "react";

import { ShipmentCards } from "@/components/reader/ShipmentCards";
import { SourcePicker } from "@/components/reader/SourcePicker";
import { UploadDialog } from "@/components/reader/UploadDialog";
import { RegistryImport } from "@/components/registry/RegistryImport";
import { pillPrimary, pillSecondary } from "@/components/review/listUi";
import { notifyListChanged } from "@/components/review/useListSteps";
import { Card } from "@/components/ui/Card";
import { ErrorLine, Notice } from "@/components/ui/StateBox";
import { colors, font, space } from "@/components/ui/tokens";
import { getShipments, refreshHistory } from "@/lib/api/history";
import { scanInbox } from "@/lib/api/reader";
import { getShipper } from "@/lib/api/settings";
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
}: {
  shipperId: string;
  shipperName: string;
  reloadKey: number;
  /** 서류를 올리거나 가져온 뒤(표·판단을 다시 읽게) */
  onChanged: () => void;
  /** 서류 대조 서랍 열기(행 id가 있으면 그 행) */
  onOpenReview: (rowId?: string) => void;
}) {
  const [ships, setShips] = useState<Shipment[] | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [open, setOpen] = useState(false);
  const [folderId, setFolderId] = useState<string | undefined>(undefined);
  const [busy, setBusy] = useState<"" | "inbox" | "refresh">("");
  const [inboxOn, setInboxOn] = useState(false);
  const [note, setNote] = useState("");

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

  const changed = () => {
    load();
    notifyListChanged();
    onChanged();
  };
  const scan = async () => {
    setBusy("inbox");
    try {
      const out = await scanInbox(shipperId);
      setNote(out.ok ? U.inboxDone(out.imported.length) : out.reason);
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
  const openUpload = (fid?: string) => {
    setFolderId(fid);
    setOpen(true);
  };
  const todo = ships?.filter((s) => s.next !== "done") ?? [];
  const group = { display: "flex", alignItems: "center", gap: space.sm, flexWrap: "wrap" } as const;
  const tag = { fontSize: font.sm, color: colors.muted, fontWeight: 700 } as const;
  const summary = { cursor: "pointer", color: colors.primary, fontSize: font.sm, fontWeight: 600, marginTop: space.sm } as const;

  return (
    <Card>
      <div style={{ display: "flex", alignItems: "center", gap: space.md, flexWrap: "wrap" }}>
        <strong style={{ fontSize: font.md }}>{B.title}</strong>
        <span style={group}>
          <span style={tag}>{B.ship}</span>
          <button type="button" style={pillPrimary} disabled={!shipperId} onClick={() => openUpload()}>
            ⇪ {B.shipPc}
          </button>
          {inboxOn && (
            <button type="button" style={pillSecondary} disabled={!shipperId || busy !== ""} onClick={scan} title={U.inboxHint}>
              {busy === "inbox" ? U.inboxBusy : U.inbox}
            </button>
          )}
        </span>
        <span style={{ ...group, borderLeft: `1px solid ${colors.border}`, paddingLeft: space.md }}>
          <span style={tag}>{B.registry}</span>
          <RegistryImport shipperId={shipperId} shipperName={shipperName} onChanged={changed} />
        </span>
        <button type="button" style={{ ...pillSecondary, marginLeft: "auto" }} disabled={!shipperId || busy !== ""} onClick={refresh}>
          ⟳ {busy === "refresh" ? T.loading : B.refresh}
        </button>
      </div>
      {note && <Notice>{note}</Notice>}
      {error !== null && <ErrorLine error={error} onRetry={load} />}

      <details>
        <summary style={summary}>{B.driveToggle}</summary>
        <SourcePicker shipperId={shipperId} shipperName={shipperName} onUploadPc={() => openUpload()} onImported={changed} />
      </details>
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
