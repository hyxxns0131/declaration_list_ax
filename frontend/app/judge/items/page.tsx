"use client";
// 탭 4 › 품목사항(12/03 회의, 12/08 여러 신고건): 검역이력에서 체크한 행을 신고건마다 유니패스 품목사항 양식(15칸)으로 모아 보기·복사·내려받기. 담당: LSY
// 고른 행은 주소(?rows=)에 담는다 — 정적 화면이라 서버 없이, 새로고침해도 같은 행.
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";

import { Button } from "@/components/ui/Button";
import { WithDownload } from "@/components/judge/DownloadIcon";
import { ItemSheetButton } from "@/components/judge/ItemSheetButton";
import {
  ACTION_BORDER,
  ItemSheetPanel,
} from "@/components/judge/ItemSheetPanel";
import { SavedItemSheets } from "@/components/judge/SavedItemSheets";
import { InfoTip } from "@/components/judge/InfoTip";
import { scheduleHistorySync } from "@/components/judge/historySync";
import {
  createItemGoogleBook,
  createItemGoogleSheet,
  createItemSheet,
  downloadItemSheet,
  getDeclarations,
  saveItemSheet,
} from "@/lib/api/judge";
import { PageHeader } from "@/components/ui/Card";
import { colors, font, space } from "@/components/ui/tokens";
import { useShipper } from "@/lib/hooks/useShipper";
import { JUDGE } from "@/lib/text/judge";

const I = JUDGE.itemsPage;
const noop = () => undefined;

type Group = { decl: string; ids: string[] };

/** ?rows=a,b,c&decls=D1,D1,D2 → 신고건마다 묶음(순서 유지). 예전 주소 ?rows=&decl=도 읽는다 */
function readGroups(): Group[] {
  const q = new URLSearchParams(window.location.search);
  const ids = (q.get("rows") ?? "")
    .split(",")
    .map((x) => x.trim())
    .filter(Boolean);
  const per = (q.get("decls") ?? "").split(",").map((x) => x.trim());
  const one = q.get("decl") ?? "";
  const out: Group[] = [];
  ids.forEach((id, i) => {
    const d = per[i] || one;
    const g = out.find((x) => x.decl === d);
    if (g) g.ids.push(id);
    else out.push({ decl: d, ids: [id] });
  });
  return out;
}

type SheetNote = { text: string; url?: string };

export default function JudgeItemsPage() {
  const { shipperId } = useShipper();
  const router = useRouter();
  const [groups, setGroups] = useState<Group[] | null>(null);
  const [names, setNames] = useState<Record<string, string>>({});
  const [sheets, setSheets] = useState<Record<string, SheetNote>>({});
  const [savedKey, setSavedKey] = useState(0);
  const [excelBusy, setExcelBusy] = useState(false);
  useEffect(() => setGroups(readGroups()), []);
  // 신고건 이름(신고건 N) = 신고건 목록 순서(검역이력 표와 같게)
  useEffect(() => {
    if (!shipperId) return;
    getDeclarations(shipperId)
      .then((ds) =>
        setNames(
          Object.fromEntries(
            ds.map((d, i) => [d.declaration_id, JUDGE.finalEdit.group(i + 1)]),
          ),
        ),
      )
      .catch(() => undefined);
  }, [shipperId]);
  // 열면 신고건마다: 이전 품목사항 목록에 저장(12/07) + 구글 시트 자동 생성(같은 신고건은 덮어씀, 12/04). 실패해도 화면은 그대로
  useEffect(() => {
    if (!shipperId || !groups) return;
    let alive = true;
    const real = groups.filter((g) => g.decl);
    for (const g of real) {
      saveItemSheet(shipperId, g.decl, g.ids)
        .then(() => alive && setSavedKey((k) => k + 1))
        .catch(() => undefined);
      setSheets((s) => ({
        ...s,
        [g.decl]: { text: JUDGE.itemSheetPage.sheetMaking },
      }));
    }
    // 여러 신고건: 구글 시트 파일 1개 + 신고건마다 탭(12/09 LSY B안)
    if (real.length > 1) {
      createItemGoogleBook(
        shipperId,
        real.map((g) => ({ declaration_id: g.decl, row_ids: g.ids })),
      )
        .then((r) => {
          if (!alive) return;
          const notes: Record<string, SheetNote> = {};
          for (const g of real) {
            const t = r.tabs.find((x) => x.declaration_id === g.decl);
            notes[g.decl] = t?.ok
              ? { text: I.bookDone(r.title ?? "", t.title ?? ""), url: t.url }
              : {
                  text: JUDGE.itemSheetPage.googleFail(
                    t?.reason ?? r.reason ?? "",
                  ),
                };
          }
          setSheets((s) => ({ ...s, ...notes }));
        })
        .catch(
          () =>
            alive &&
            setSheets((s) => ({
              ...s,
              ...Object.fromEntries(
                real.map((g) => [
                  g.decl,
                  { text: JUDGE.itemSheetPage.googleFail("") },
                ]),
              ),
            })),
        );
      return () => {
        alive = false;
      };
    }
    for (const g of real) {
      createItemGoogleSheet(shipperId, g.decl, g.ids)
        .then((r) => {
          if (!alive) return;
          const note = r.ok
            ? {
                text: JUDGE.itemSheetPage.googleDone(r.title ?? ""),
                url: r.url ?? undefined,
              }
            : { text: JUDGE.itemSheetPage.googleFail(r.reason ?? "") };
          setSheets((s) => ({ ...s, [g.decl]: note }));
        })
        .catch(
          () =>
            alive &&
            setSheets((s) => ({
              ...s,
              [g.decl]: { text: JUDGE.itemSheetPage.googleFail("") },
            })),
        );
    }
    return () => {
      alive = false;
    };
  }, [shipperId, groups]);
  const onRowChanged = useCallback(() => {
    if (shipperId) scheduleHistorySync(shipperId);
  }, [shipperId]);
  const allIds = (groups ?? []).flatMap((g) => g.ids);
  // 신고용 엑셀을 신고건마다 하나씩 차례로 받기(12/09 LSY). 브라우저가 '여러 파일 받기 허용'을 물을 수 있음
  const [eachMsg, setEachMsg] = useState<string[]>([]);
  const eachExcel = async () => {
    if (!groups) return;
    setExcelBusy(true);
    const fails: string[] = [];
    for (const g of groups) {
      try {
        const out = await createItemSheet(g.ids);
        await downloadItemSheet(out.file_id, out.filename);
      } catch (e) {
        fails.push(
          I.eachExcelFail(
            names[g.decl] ?? g.decl,
            e instanceof Error ? e.message : "",
          ),
        );
      }
    }
    setEachMsg(fails);
    setExcelBusy(false);
  };

  return (
    <div style={{ display: "grid", gap: space.md }}>
      <PageHeader title={I.titleOf(shipperId)} />
      <Link href="/judge/item-sheet/" style={{ fontSize: font.sm }}>
        {I.back}
      </Link>
      {groups === null ? null : allIds.length === 0 ? (
        <p style={{ color: colors.muted, margin: 0 }}>{I.empty}</p>
      ) : (
        <>
          <div
            style={{
              display: "flex",
              gap: space.sm,
              alignItems: "center",
              flexWrap: "wrap",
            }}
          >
            <InfoTip lines={JUDGE.info.keys} />
            {groups.length > 1 && (
              <>
                {/* 신고용 엑셀 신고건마다 1개(12/09 LSY). 검토용 한 파일은 검역이력에 있어 여기서는 뺌 */}
                <Button
                  small
                  variant="soft"
                  disabled={excelBusy || !shipperId}
                  onClick={eachExcel}
                >
                  <WithDownload>{I.eachExcel(groups.length)}</WithDownload>
                </Button>
                {eachMsg.map((m) => (
                  <span
                    key={m}
                    style={{ fontSize: font.sm, color: colors.mismatch }}
                  >
                    {m}
                  </span>
                ))}
              </>
            )}
          </div>
          {groups.map((g) => {
            const sheet = sheets[g.decl];
            return (
              <div
                key={g.decl + g.ids.join(",")}
                style={{ display: "grid", gap: space.xs }}
              >
                {sheet?.text && (
                  <p
                    style={{
                      margin: 0,
                      fontSize: font.sm,
                      color: colors.muted,
                    }}
                  >
                    {sheet.text}
                  </p>
                )}
                <ItemSheetPanel
                  title={
                    groups.length > 1
                      ? I.pickedGroup(names[g.decl] ?? g.decl, g.ids.length)
                      : I.picked(g.ids.length)
                  }
                  rowIds={g.ids}
                  onRowChanged={onRowChanged}
                  showHelp={false}
                  onClose={() => router.push("/judge/item-sheet/")}
                  // 버튼 3개를 한 줄에: 만들기(파랑) · 시트 열기 · 전체 복사(패널 안), 12/07 LSY 가독성
                  actions={
                    <>
                      {shipperId && (
                        <ItemSheetButton
                          shipperId={shipperId}
                          selectedRowIds={g.ids}
                          onCreated={noop}
                          lazy
                        />
                      )}
                      {/* 자리를 늘 잡아 둔다 — 주소가 늦게 와도 버튼이 중간에 튀어나오지 않게(12/07) */}
                      {sheet?.url ? (
                        <a
                          href={sheet.url}
                          target="_blank"
                          rel="noreferrer"
                          style={{ textDecoration: "none" }}
                        >
                          <Button style={{ borderColor: ACTION_BORDER }}>
                            {I.openSheet}
                          </Button>
                        </a>
                      ) : (
                        <Button disabled style={{ borderColor: ACTION_BORDER }}>
                          {I.openSheet}
                        </Button>
                      )}
                    </>
                  }
                />
              </div>
            );
          })}
        </>
      )}
      {shipperId && (
        <SavedItemSheets
          shipperId={shipperId}
          reloadKey={savedKey}
          onRowChanged={onRowChanged}
        />
      )}
    </div>
  );
}
