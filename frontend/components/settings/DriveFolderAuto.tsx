"use client";
// 규칙 설정 › 접수: 드라이브 접수 폴더 자동 표시(12/02). 화주를 고르면 화주 폴더(화면에서 등록한 화주는 입력한 화주명, 12/11 —
// A사·B사는 예전처럼 A사 → A기업)를 서버가 찾아 연결하고
// 안의 항목을 '접수 건'·'제품 자료'로 나눠 펼치고 접는 목록으로 보여 준다(결과물은 제외, 처리완료는 접수 건에 표시 12/09). 폴더 고르기·연결 버튼은 없다. 폴더·파일 ID는 오지 않고, 이름은 서버가 화주명을 가린 값.
// 화주명 목록이 없으면 실명을 가릴 수 없어 서버가 이름을 null로 보낸다(종류만). 담당: JUJ
// 목록 캐시(12/09): 화주마다 처음 한 번만 드라이브에서 조회하고(driveFolderCache), 다시 열면 기억한 목록을 바로 보인다.
// [다시 불러오기]만 새로 조회해 성공하면 교체한다. 갱신 중·실패에도 기억한 목록은 그대로 둔다.
// 12/11: 다른 화주에 연결된 폴더는 연결하지 않고(taken), 자료가 든 폴더는 [이 폴더 연결]로 확인받은 뒤에만 연결한다.
// 12/11: 신규 화주 드라이브 준비(화주명 폴더 + 기본 폴더 4개)는 등록 때 서버가 한 번 한다. 목록을 열 때는 만들지 않고,
// 준비 전·실패면 '화주 등록 완료 / 드라이브 준비 실패'와 [드라이브 폴더 준비]·[다시 시도](없는 것만 이어서)를 보인다.
import { useEffect, useRef, useState } from "react";

import { DriveImportButton } from "@/components/settings/DriveImportButton";
import { peek, refresh, UPDATED, type DriveFolderEntry } from "@/components/settings/driveFolderCache";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { colors, font, radius, space } from "@/components/ui/tokens";
import { ApiError } from "@/lib/api/client";
import {
  confirmDriveFolder,
  prepareBaseFolders,
  type BaseFolders,
  type DriveItem,
  type DriveSetupResult,
} from "@/lib/api/settings";
import { SETTINGS } from "@/lib/text/settings";

const D = SETTINGS.drive;

const codeOf = (e: unknown) => (e instanceof ApiError ? e.code : "");

export function DriveFolderAuto({ shipperId }: { shipperId: string }) {
  // 화면에 보이는 결과(기억한 것 또는 방금 받은 것). shipperId를 같이 들고 있어 다른 화주 결과는 쓰지 않는다
  const [shown, setShown] = useState<DriveFolderEntry | null>(() => peek(shipperId));
  const [busy, setBusy] = useState<"idle" | "loading" | "refreshing">("idle");
  const [loadError, setLoadError] = useState<string | null>(null); // 보일 목록이 없을 때의 조회 오류
  const [refreshError, setRefreshError] = useState<string | null>(null); // 기억한 목록은 있는데 새로 조회가 실패
  const seq = useRef(0); // 요청 차례: 화주를 바꾸거나 다시 부른 뒤 늦게 온 응답은 버린다
  // 드라이브 준비 [다시 시도](12/11): 버튼 결과. 끝나면 목록을 다시 불러 연결·새 폴더가 보이게 한다
  const [baseRetry, setBaseRetry] = useState<{
    shipperId: string;
    result: DriveSetupResult | null;
    busy: boolean;
  } | null>(null);
  // [이 폴더 연결](12/11): 진행 중인 화주 id와 실패 문구(다른 화주로 바꾸면 보이지 않음)
  const [confirming, setConfirming] = useState<{ shipperId: string; busy: boolean; error: string | null } | null>(null);

  const fetchNow = (keepShown: boolean) => {
    const my = ++seq.current;
    setBusy(keepShown ? "refreshing" : "loading");
    setLoadError(null);
    setRefreshError(null);
    refresh(shipperId)
      .then((entry) => {
        if (seq.current !== my) return;
        setShown(entry);
        setBusy("idle");
      })
      .catch((e: unknown) => {
        if (seq.current !== my) return;
        const message = D.errors[codeOf(e)] ?? D.errorDefault; // 서버 메시지는 그대로 보이지 않는다
        if (keepShown) setRefreshError(message);
        else setLoadError(message);
        setBusy("idle");
      });
  };

  useEffect(() => {
    if (!shipperId) return;
    const cached = peek(shipperId);
    setShown(cached);
    setLoadError(null);
    setRefreshError(null);
    if (cached) {
      seq.current += 1; // 이전 화주의 늦은 응답은 버린다
      setBusy("idle"); // 기억한 목록이 있으면 드라이브를 다시 부르지 않는다
      return;
    }
    fetchNow(false);
    // fetchNow는 shipperId만 쓴다(화주가 바뀔 때만 다시 실행)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [shipperId]);

  // 다른 부품이 목록을 새로 받으면(자료 폴더 정리 저장 뒤, 12/11) 기억한 목록을 다시 읽는다
  useEffect(() => {
    const onUpdated = (e: Event) => {
      if ((e as CustomEvent<string>).detail !== shipperId) return;
      const cached = peek(shipperId);
      if (cached) setShown(cached);
    };
    window.addEventListener(UPDATED, onUpdated);
    return () => window.removeEventListener(UPDATED, onUpdated);
  }, [shipperId]);

  const view = shown && shown.shipperId === shipperId ? shown : null;
  const data = view?.data ?? null;
  const reload = () => fetchNow(data !== null && data.status === "connected");

  // 폴더 열기: 지금 고른 화주의 결과에 든 주소일 때만 링크로(이전 화주 주소가 남지 않게)
  const openReady = view && data?.status === "connected" ? view.link : null;
  const openError =
    view && data?.status === "connected" && !view.link
      ? (D.openErrors[view.linkError ?? ""] ?? D.openErrorDefault)
      : null;
  const openHint =
    busy === "loading" ? D.openChecking : openError ?? (openReady ? D.openTitle(openReady.label) : D.openDisabled);

  const line = { fontSize: font.sm, color: colors.muted, marginTop: space.xs } as const;

  const mineConfirm = confirming && confirming.shipperId === shipperId ? confirming : null;
  const confirmFolder = () => {
    const token = data?.status === "confirm_needed" ? data.confirm_token : undefined;
    if (!token) return;
    const sid = shipperId;
    setConfirming({ shipperId: sid, busy: true, error: null });
    confirmDriveFolder(sid, token)
      .then(() => {
        setConfirming(null);
        if (sid === shipperId) fetchNow(false); // 연결된 목록·폴더 열기 주소를 새로 받아 기억한다
      })
      .catch((e: unknown) => {
        setConfirming({ shipperId: sid, busy: false, error: D.errors[codeOf(e)] ?? D.errorDefault });
      });
  };

  const mineRetry = baseRetry && baseRetry.shipperId === shipperId ? baseRetry : null;
  const base: BaseFolders | null = data?.status === "connected" ? (data.base_folders ?? null) : null;
  const setup = data?.setup ?? null;
  // 준비 안내: 준비 대상(화면에서 등록한 신규 화주)이고, 폴더가 없거나 연결됐는데 기본 폴더가 준비되지 않았을 때.
  // 확인 필요·여러 개·다른 화주 연결은 위 안내대로 사람이 정리한 뒤 [다시 불러오기]/[이 폴더 연결]로 푼다
  const needSetup =
    !!setup?.can_prepare &&
    (data?.status === "not_found" || (data?.status === "connected" && base?.state !== "ready"));
  const lastTry = mineRetry?.result ?? null;
  const failReason =
    lastTry?.state === "failed" ? lastTry.reason : setup?.state === "failed" ? setup.reason : null;
  const retryBase = () => {
    const sid = shipperId;
    setBaseRetry({ shipperId: sid, result: mineRetry?.result ?? null, busy: true });
    prepareBaseFolders(sid)
      .then((result) => {
        setBaseRetry({ shipperId: sid, result, busy: false });
        // 준비됨이든 사람 확인이 필요한 상태든 목록을 새로 받아 지금 상태(연결·안내)를 보인다. 실패면 기억한 목록 유지
        if (result.state !== "failed" && sid === shipperId) fetchNow(false);
      })
      .catch((e: unknown) => {
        const reason = codeOf(e) || "unknown";
        setBaseRetry({
          shipperId: sid,
          result: { state: "failed", reason, label: "", folder_created: false, created: [] },
          busy: false,
        });
      });
  };
  const done = lastTry?.state === "ready" ? lastTry : null;

  return (
    <div>
      <div style={{ display: "flex", alignItems: "center", gap: space.sm, flexWrap: "wrap" }}>
        <span>{SETTINGS.driveFolder}</span>
        {busy === "loading" && <span style={{ color: colors.muted }}>{D.loading}</span>}
        {data?.status === "connected" && (
          <span role="status" style={{ fontWeight: 600, color: colors.text }}>
            {D.connected(data.label)}
          </span>
        )}
        {openReady ? (
          <a
            href={openReady.url}
            target="_blank"
            rel="noopener noreferrer"
            title={openHint}
            style={{
              border: `1px solid ${colors.primary}`,
              borderRadius: radius,
              padding: `2px ${space.sm}px`,
              fontSize: font.sm,
              color: colors.primary,
              background: colors.bg,
              textDecoration: "none",
              whiteSpace: "nowrap",
            }}
          >
            {D.open}
          </a>
        ) : (
          <Button small disabled title={openHint} aria-label={`${D.open} — ${openHint}`}>
            {D.open}
          </Button>
        )}
        <Button small onClick={reload} disabled={busy !== "idle"}>
          {busy === "refreshing" ? D.refreshing : D.retry}
        </Button>
        {/* [다시 불러오기] 바로 오른쪽(12/11): 연결된 화주 폴더 › 선적서류 안 접수 폴더를 골라 검역 리스트로 가져오기. 좁으면 줄바꿈 */}
        <DriveImportButton
          shipperId={shipperId}
          label={data?.label ?? ""}
          linkState={data ? data.status : busy === "loading" ? null : "none"}
          items={data?.items ?? []}
          namesHidden={data?.names_hidden ?? false}
          truncated={data?.truncated ?? false}
        />
      </div>
      {view && data?.status === "connected" && (
        <div style={line}>
          {D.fetchedAt(view.fetchedAt)} {D.cacheHint}
        </div>
      )}
      {base?.state === "ready" && (
        <div role="status" data-testid="base-folders" style={line}>
          {done?.folder_created && `${D.setupFolderCreated(done.label)} `}
          {D.baseReady(done?.created ?? base.created)}
        </div>
      )}
      {needSetup && (
        <div
          role={failReason ? "alert" : "status"}
          data-testid="drive-setup"
          style={{ ...line, color: failReason ? colors.mismatch : colors.text }}
        >
          <div>
            {failReason
              ? D.setupFailed(D.baseReasons[failReason] ?? D.baseReasonDefault)
              : D.setupPending(data?.label ?? "")}
            {lastTry && D.basePartial(lastTry.created)}
          </div>
          {failReason && <div style={{ color: colors.muted }}>{D.setupContinue}</div>}
          <Button small onClick={retryBase} disabled={!!mineRetry?.busy || busy !== "idle"}>
            {mineRetry?.busy ? D.setupBusy : failReason ? D.setupRetry : D.setupButton}
          </Button>
        </div>
      )}
      {busy === "refreshing" && (
        <div role="status" style={line}>
          {D.refreshingNote}
        </div>
      )}
      {refreshError && (
        <div role="alert" style={{ ...line, color: colors.mismatch }}>
          {D.refreshFailed(refreshError)}
        </div>
      )}
      {openError && (
        <div role="alert" style={line}>
          {openError}
        </div>
      )}

      {loadError && (
        <div role="alert" style={line}>
          {loadError} {D.retryHint}
        </div>
      )}
      {data?.status === "not_found" && !needSetup && (
        <div role="alert" style={line}>
          {D.notFound(data.label)}
        </div>
      )}
      {data?.status === "ambiguous" && (
        <div role="alert" style={line}>
          {D.ambiguous(data.label)}
        </div>
      )}
      {data?.status === "taken" && (
        <div role="alert" style={line}>
          {D.taken(data.label)}
        </div>
      )}
      {data?.status === "confirm_needed" && (
        <div role="alert" data-testid="drive-folder-confirm" style={{ ...line, color: colors.text }}>
          <div>{D.confirmNeeded(data.label)}</div>
          {data.reregistered && <div style={{ color: colors.needCheck }}>{D.confirmReregistered}</div>}
          <div style={{ color: colors.muted }}>{D.confirmNoInherit}</div>
          <Button small onClick={confirmFolder} disabled={!!mineConfirm?.busy || busy !== "idle" || !data.confirm_token}>
            {mineConfirm?.busy ? D.confirming : D.confirmButton}
          </Button>
          {mineConfirm?.error && <div style={{ color: colors.mismatch }}>{mineConfirm.error}</div>}
        </div>
      )}

      {data?.status === "connected" && (
        <div style={{ marginTop: space.sm }}>
          <div style={{ fontSize: font.sm, fontWeight: 600, color: colors.text }}>{D.itemsTitle}</div>
          {/* 화주 폴더 바로 아래 폴더 이름으로 나눈 두 영역(12/08). 같은 항목은 한쪽에만 온다.
              처리완료(12/09)는 접수 건 끝에 '처리완료' 표시로(조회용), 결과물은 서버가 빼고 보낸다 */}
          <IntakeArea items={data.items ?? []} />
          <TreeArea
            title={D.productTitle}
            count={topCount(data.product_items ?? [])}
            empty={(data.product_items ?? []).length === 0 ? D.productEmpty : null}
            items={data.product_items ?? []}
            topBadge={D.productTopBadge}
          />
          {(data.excluded ?? []).length > 0 && <div style={line}>{D.excluded(data.excluded)}</div>}
          {data.names_hidden && <div style={line}>{D.namesHidden}</div>}
          {data.truncated && (
            <div style={line}>{D.truncated((data.items ?? []).length + (data.product_items ?? []).length)}</div>
          )}
        </div>
      )}

      <div style={line}>{D.note}</div>
    </div>
  );
}

type Node = { item: DriveItem; children: Node[] };

/** 깊이(depth) 순서로 온 평평한 목록 → 나무(폴더 바로 다음의 더 깊은 항목이 그 안 항목) */
function toTree(items: DriveItem[]): Node[] {
  const roots: Node[] = [];
  const stack: Node[] = [];
  for (const item of items) {
    const node: Node = { item, children: [] };
    while (stack.length && stack[stack.length - 1].item.depth >= item.depth) stack.pop();
    (stack.length ? stack[stack.length - 1].children : roots).push(node);
    stack.push(node);
  }
  return roots;
}

/** 화주 폴더 바로 아래 항목 수 */
const topCount = (items: DriveItem[]) => items.filter((i) => i.depth <= 1).length;

/** 접수 건: 새 접수 건 + 처리완료(조회용). 처리완료만 있으면 '새 접수 건 없음'을 함께 알린다 */
function IntakeArea({ items }: { items: DriveItem[] }) {
  const fresh = items.filter((i) => !i.done);
  const done = items.filter((i) => i.done);
  const freshTop = topCount(fresh);
  const doneTop = topCount(done);
  const empty = items.length === 0 ? D.intakeEmpty : freshTop === 0 ? D.intakeOnlyDone : null;
  return (
    <TreeArea
      title={D.intakeTitle}
      count={items.length ? D.intakeCount(freshTop, doneTop) : ""}
      empty={empty}
      items={items}
      note={doneTop > 0 ? D.doneNote : null}
    />
  );
}

/** 한 영역의 목록(폴더는 펼치고 접기). empty가 있으면 목록 위에 안내, 항목이 없으면 안내만 */
function TreeArea({
  title,
  count,
  empty,
  items,
  topBadge,
  note,
}: {
  title: string;
  count: string | number;
  empty: string | null;
  items: DriveItem[];
  /** 화주 폴더 바로 아래 폴더에 붙일 표시(제품 자료의 '상위 폴더') */
  topBadge?: string;
  note?: string | null;
}) {
  const muted = { fontSize: font.sm, color: colors.muted, marginTop: space.xs } as const;
  return (
    <section aria-label={title} style={{ marginTop: space.sm }}>
      <div style={{ fontSize: font.sm, fontWeight: 600, color: colors.text }}>
        {title}{" "}
        {count !== "" && count !== 0 && <span style={{ color: colors.muted, fontWeight: 400 }}>({count})</span>}
      </div>
      {empty && <div style={muted}>{empty}</div>}
      {items.length > 0 && (
        <ul
          role="tree"
          aria-label={title}
          style={{
            listStyle: "none",
            margin: `${space.xs}px 0 0`,
            padding: 0,
            border: `1px solid ${colors.border}`,
            borderRadius: radius,
            maxHeight: 360,
            overflowY: "auto",
          }}
        >
          {toTree(items).map((n, i) => (
            <TreeRow key={i} node={n} first={i === 0} topBadge={topBadge} />
          ))}
        </ul>
      )}
      {note && items.length > 0 && <div style={muted}>{note}</div>}
    </section>
  );
}

function TreeRow({ node, first, topBadge }: { node: Node; first: boolean; topBadge?: string }) {
  const { item, children } = node;
  const isFolder = item.kind === "folder";
  const top = item.depth <= 1;
  // 처음 상태: 화주 폴더 바로 아래 폴더는 펼침(처리완료는 접어 둠), 그 아래 폴더는 접어 둠
  const [open, setOpen] = useState(top && !item.done);
  const name = item.name ?? D.hiddenName;
  const canToggle = isFolder && children.length > 0;
  return (
    <li role="treeitem" aria-expanded={canToggle ? open : undefined} aria-selected={false}>
      <div
        style={{
          display: "flex",
          alignItems: "center",
          gap: space.sm,
          // 깊이만큼 들여쓰기(화주 폴더 → 묶음 폴더 → 건별 폴더 → 서류)
          padding: `${space.xs}px ${space.sm}px ${space.xs}px ${space.sm + (Math.max(item.depth, 1) - 1) * 18}px`,
          borderTop: first && top ? "none" : `1px solid ${colors.line}`,
          fontSize: font.sm,
          background: isFolder ? colors.bgSubtle : undefined,
        }}
      >
        {canToggle ? (
          <button
            type="button"
            onClick={() => setOpen((o) => !o)}
            aria-label={open ? D.collapse(name) : D.expand(name)}
            style={{ border: "none", background: "none", cursor: "pointer", padding: 0, width: 16, color: colors.muted }}
          >
            {open ? "▾" : "▸"}
          </button>
        ) : (
          <span style={{ width: 16 }} />
        )}
        <span style={{ minWidth: 56, color: colors.muted }}>{D.kinds[item.kind] ?? D.kinds.other}</span>
        <span
          style={{
            minWidth: 0,
            overflowWrap: "anywhere",
            color: item.name && !(item.done && !top) ? colors.text : colors.muted,
            fontWeight: isFolder ? 600 : undefined,
          }}
        >
          {name}
        </span>
        {top && item.done && <Badge tone="ok">{D.doneBadge}</Badge>}
        {top && isFolder && !item.done && topBadge && <Badge tone="info">{topBadge}</Badge>}
        {isFolder && children.length > 0 && (
          <span style={{ color: colors.muted, whiteSpace: "nowrap" }}>{D.childCount(children.length)}</span>
        )}
      </div>
      {canToggle && open && (
        <ul role="group" style={{ listStyle: "none", margin: 0, padding: 0 }}>
          {children.map((c, i) => (
            <TreeRow key={i} node={c} first={false} />
          ))}
        </ul>
      )}
    </li>
  );
}
