"use client";
// 품목사항 내보내기 부품 — 탭 4(신고건 묶음)에 탭 5 기능을 옮김(피드백 11/30, A안: 탭 5는 당분간 그대로).
// - ItemExportBar: [신고용: 신고건별 ZIP] [검토용 전체 엑셀] [같은 품목끼리…](창) + 결과 안내
// - GoogleSheetButton: 신고건 1건 → 연습용 드라이브에 구글 시트
// 데이터·규칙은 a3_judge API 그대로(AI 없음). 담당: LSY
import { WithDownload } from "@/components/judge/DownloadIcon";
import { useEffect, useState } from "react";

import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { Modal } from "@/components/ui/Modal";
import { ErrorLine, Notice, Skeleton } from "@/components/ui/StateBox";
import { colors, font, space } from "@/components/ui/tokens";
import {
  createItemBulk,
  createItemGoogleSheet,
  downloadItemBulk,
  downloadItemReview,
  getItemGroups,
} from "@/lib/api/judge";
import type { GoogleSheetOut } from "@/lib/api/judge";
import { JUDGE } from "@/lib/text/judge";
import type { ItemBulkOut, ItemGroup, ItemGroupBasis } from "@/lib/types/judge";

const I = JUDGE.itemSheetPage;
const P = JUDGE.page;
const BASES: ItemGroupBasis[] = ["material", "factory", "product", "record"];

function BulkResult({ result }: { result: ItemBulkOut }) {
  return (
    <Notice tone={result.excluded.length ? "warn" : "info"}>
      <div>{I.done(result.included.length, result.excluded.length)}</div>
      {result.excluded.length > 0 && (
        <ul style={{ margin: `${space.xs}px 0 0`, paddingLeft: space.lg, fontSize: font.sm }}>
          {result.excluded.map((x) => (
            <li key={x.declaration_id}>
              {P.group(x.number)}: {x.reasons.join(" / ")}
            </li>
          ))}
        </ul>
      )}
    </Notice>
  );
}

function GroupsDialog({
  shipperId,
  onClose,
  onDone,
}: {
  shipperId: string;
  onClose: () => void;
  onDone: (out: ItemBulkOut) => void;
}) {
  const [basis, setBasis] = useState<ItemGroupBasis>("material");
  const [groups, setGroups] = useState<ItemGroup[] | null>(null);
  const [picked, setPicked] = useState<Set<string>>(new Set());
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);

  useEffect(() => {
    setGroups(null);
    setPicked(new Set());
    getItemGroups(shipperId, basis).then(setGroups).catch(setError);
  }, [shipperId, basis]);

  const run = async () => {
    setBusy(true);
    setError(null);
    try {
      const out = await createItemBulk(shipperId, { groupBy: basis, groups: [...picked] });
      await downloadItemBulk(out.file_id, out.filename);
      onDone(out);
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  };

  return (
    <Modal
      title={I.byGroup}
      onClose={onClose}
      footer={
        <Button variant="primary" disabled={!picked.size || busy} onClick={run}>
          <WithDownload>{busy ? I.making : I.downloadGroups(picked.size)}</WithDownload>
        </Button>
      }
    >
      <div style={{ display: "flex", alignItems: "center", gap: space.sm, flexWrap: "wrap", marginBottom: space.sm }}>
        <span style={{ fontSize: font.sm }}>{I.basis}</span>
        {BASES.map((b) => (
          <Badge key={b} tone={b === basis ? "info" : "neutral"} active={b === basis} onClick={() => setBasis(b)}>
            {I.bases[b]}
          </Badge>
        ))}
      </div>
      {error !== null && <ErrorLine error={error} />}
      {groups === null && error === null && <Skeleton lines={2} />}
      {groups && groups.length === 0 && <div style={{ color: colors.muted }}>{P.empty}</div>}
      {groups && groups.length > 0 && (
        <div style={{ display: "grid", gap: space.xs }}>
          {groups.map((g) => (
            <label key={g.key} style={{ display: "flex", gap: space.sm, alignItems: "flex-start", cursor: "pointer" }}>
              <input
                type="checkbox"
                checked={picked.has(g.key)}
                onChange={(e) => {
                  const next = new Set(picked);
                  if (e.target.checked) next.add(g.key);
                  else next.delete(g.key);
                  setPicked(next);
                }}
              />
              <span>
                <strong>{g.label}</strong>
                <div style={{ fontSize: font.sm, color: colors.muted }}>{I.groupCount(g.count, g.numbers)}</div>
              </span>
            </label>
          ))}
        </div>
      )}
      <p style={{ margin: `${space.sm}px 0 0`, fontSize: font.sm, color: colors.muted }}>{I.groupNote}</p>
    </Modal>
  );
}

export function ItemExportBar({ shipperId, disabled }: { shipperId: string; disabled?: boolean }) {
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<ItemBulkOut | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [dialog, setDialog] = useState(false);

  const all = async () => {
    setBusy(true);
    setError(null);
    setResult(null);
    try {
      const out = await createItemBulk(shipperId, {});
      setResult(out);
      await downloadItemBulk(out.file_id, out.filename);
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  };

  const review = async () => {
    setBusy(true);
    setError(null);
    try {
      await downloadItemReview(shipperId, I.reviewFile(shipperId));
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  };

  const off = !shipperId || busy || disabled;
  return (
    <div style={{ display: "grid", gap: space.xs }}>
      <div style={{ display: "flex", gap: space.xs, flexWrap: "wrap", justifyContent: "flex-end" }}>
        <Button small onClick={all} disabled={off} title={I.allHint}>
          <WithDownload>{busy ? I.making : I.all}</WithDownload>
        </Button>
        <Button small onClick={review} disabled={off} title={I.reviewHint}>
          <WithDownload>{I.review}</WithDownload>
        </Button>
        <Button small variant="ghost" onClick={() => setDialog(true)} disabled={off}>
          {I.byGroup}…
        </Button>
      </div>
      {error !== null && <ErrorLine error={error} />}
      {result && <BulkResult result={result} />}
      {dialog && (
        <GroupsDialog
          shipperId={shipperId}
          onClose={() => setDialog(false)}
          onDone={(out) => {
            setResult(out);
            setDialog(false);
          }}
        />
      )}
    </div>
  );
}

export function GoogleSheetButton({
  shipperId,
  declarationId,
  onResult,
}: {
  shipperId: string;
  declarationId: string;
  onResult: (out: GoogleSheetOut | null, error?: unknown) => void;
}) {
  const [busy, setBusy] = useState(false);
  const make = async () => {
    setBusy(true);
    onResult(null);
    try {
      onResult(await createItemGoogleSheet(shipperId, declarationId));
    } catch (e) {
      onResult(null, e);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Button small variant="ghost" onClick={make} disabled={!shipperId || busy} title={I.googleHint}>
      {busy ? I.googleMaking : I.google}
    </Button>
  );
}

export function GoogleSheetNotice({ out }: { out: GoogleSheetOut }) {
  return (
    <Notice tone={out.ok ? "info" : "warn"}>
      {out.ok ? I.googleDone(out.title ?? "") : I.googleFail(out.reason ?? "")}{" "}
      {out.ok && out.url && (
        <a href={out.url} target="_blank" rel="noreferrer">
          {I.googleOpen}
        </a>
      )}
    </Notice>
  );
}
