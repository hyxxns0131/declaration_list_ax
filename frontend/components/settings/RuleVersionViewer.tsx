"use client";
// ⑤ 규칙 버전 보기 (AGENTS 5-6, 12/03). 지금 보기 / 과거 버전 보기를 나눈다. 담당: JUJ
// - 과거 기록은 읽기 전용: 설정 저장·행 수정 없음. 예외 하나 — 마지막 날 고치기는 원래 기록을 두고 수정 한 줄을 추가한다(HS 결정 12/04).
// - core 한계: '기록 0건'과 '조회 실패'를 구분하지 못한다 → 빈 목록을 '기록 없음'으로 단정하지 않고 서버 안내를 그대로 보인다.
import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type CSSProperties,
} from "react";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { Card } from "@/components/ui/Card";
import {
  EmptyState,
  ErrorLine,
  Notice,
  Skeleton,
} from "@/components/ui/StateBox";
import { colors, font, space } from "@/components/ui/tokens";
import {
  fixHeldRecordEnd,
  fixRuleVersionEnd,
  getCurrentRuleView,
  getHeldRecord,
  getRuleVersion,
  listRuleVersions,
  type CurrentRuleView,
  type EndFix,
  type HeldRecordDetail,
  type RuleChange,
  type RuleVersionDetail,
  type RuleVersionList,
  type VersionSnapshot,
} from "@/lib/api/settings";
import { SETTINGS } from "@/lib/text/settings";

const TX = SETTINGS.versions;
type Pick = "current" | number | `held:${string}`; // 숫자 = Supabase 버전 id, held:<key> = 이 PC 보관 기록
type Shown =
  | { kind: "current"; c: CurrentRuleView }
  | { kind: "past"; v: RuleVersionDetail }
  | { kind: "held"; h: HeldRecordDetail };
type Load<T> =
  | { state: "loading" }
  | { state: "error"; error: unknown }
  | { state: "done"; data: T };

function fmt(v: unknown): string {
  if (v === true) return TX.yes;
  if (v === false) return TX.no;
  if (v === null || v === undefined || v === "") return TX.empty;
  if (Array.isArray(v)) return v.length ? v.map(fmt).join(", ") : TX.empty;
  if (typeof v === "object") return JSON.stringify(v);
  return String(v);
}

const cell: CSSProperties = {
  padding: `${space.xs}px ${space.sm}px`,
  borderBottom: `1px solid ${colors.line}`,
  whiteSpace: "nowrap",
  fontSize: font.sm,
};
const head: CSSProperties = {
  ...cell,
  color: colors.thText,
  fontWeight: 600,
  background: colors.bgSubtle,
};

function Grid({ columns, rows }: { columns: string[]; rows: string[][] }) {
  if (!rows.length) return <EmptyState text={TX.noRows} />;
  return (
    <div style={{ overflowX: "auto" }}>
      <table style={{ borderCollapse: "collapse", width: "100%" }}>
        <thead>
          <tr>
            {columns.map((c) => (
              <th key={c} style={head}>
                {c}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((r, i) =>
            r.length === 0 ? (
              // 빈 행 = 신고건 경계(검역이력 시트와 같음)
              <tr key={i} aria-hidden>
                <td
                  colSpan={columns.length}
                  style={{ height: space.sm, background: colors.bgSubtle }}
                />
              </tr>
            ) : (
              <tr key={i}>
                {columns.map((c, j) => (
                  <td key={c} style={cell}>
                    {r[j] ?? ""}
                  </td>
                ))}
              </tr>
            ),
          )}
        </tbody>
      </table>
    </div>
  );
}

function Changes({ changed }: { changed: RuleChange[] }) {
  if (!changed.length) return <EmptyState text={TX.changedNone} />;
  return (
    <table style={{ borderCollapse: "collapse", width: "100%" }}>
      <thead>
        <tr>
          <th style={head}>{TX.changeKey}</th>
          <th style={head}>{TX.changeBefore}</th>
          <th style={head}>{TX.changeAfter}</th>
        </tr>
      </thead>
      <tbody>
        {changed.map((c) => (
          <tr key={c.key}>
            <td style={cell}>{c.key}</td>
            <td style={cell}>{fmt(c.before)}</td>
            <td style={cell}>{fmt(c.after)}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

function RulesList({
  title,
  rules,
}: {
  title: string;
  rules: Record<string, unknown>;
}) {
  const keys = Object.keys(rules).sort();
  return (
    <details style={{ marginTop: space.md }}>
      <summary style={{ cursor: "pointer", fontWeight: 600 }}>{title}</summary>
      <table
        style={{
          borderCollapse: "collapse",
          width: "100%",
          marginTop: space.sm,
        }}
      >
        <tbody>
          {keys.map((k) => (
            <tr key={k}>
              <td style={{ ...cell, color: colors.muted }}>{k}</td>
              <td style={{ ...cell, whiteSpace: "normal" }}>{fmt(rules[k])}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </details>
  );
}

function SnapshotTables({ snap }: { snap: VersionSnapshot | null }) {
  if (!snap) return <Notice tone="warn">{TX.snapshotMissing}</Notice>;
  const history = snap.history ?? { columns: [], rows: [] };
  const items = snap.item_sheet ?? { columns: [], declarations: [] };
  const rowCount = history.rows.filter((r) => r.length > 0).length;
  return (
    <>
      {snap.at && (
        <p style={{ color: colors.muted, fontSize: font.sm }}>
          {TX.snapshotAt(snap.at)}
        </p>
      )}
      <Card title={TX.historyTitle(rowCount)}>
        <Grid columns={history.columns} rows={history.rows} />
      </Card>
      <Card title={TX.itemTitle} style={{ marginTop: space.md }}>
        {items.declarations.length === 0 ? (
          <EmptyState text={TX.noDeclarations} />
        ) : (
          items.declarations.map((d) => (
            <div
              key={d.declaration_id ?? d.no}
              style={{ marginBottom: space.md }}
            >
              <div style={{ fontWeight: 600, marginBottom: space.xs }}>
                {TX.declarationTitle(d.no, d.record_nos ?? [])}
              </div>
              <Grid columns={items.columns} rows={d.rows} />
            </div>
          ))
        )}
      </Card>
    </>
  );
}

/** 마지막 날 수정 이력 한 줄씩, 최신 먼저(JUJ 12/04): "12/4 수정: 종료일 12/10 → 12/12".
 *  수정 전 값 = 바로 앞 수정 값(첫 수정은 처음 기록). local = 이 PC에만(Supabase 연결 대기) */
function FixLines({
  original,
  fixes,
}: {
  original: string | null;
  fixes: EndFix[];
}) {
  if (!fixes.length) return null;
  const lines = fixes.map((f, i) => ({
    key: `${i}:${f.created_at ?? ""}`,
    text: TX.fixLine(
      f.created_at,
      i === 0 ? original : (fixes[i - 1]?.valid_to ?? null),
      f.valid_to,
    ),
    local: Boolean(f.local),
  }));
  return (
    <div style={{ margin: `${space.xs}px 0` }}>
      <span style={{ color: colors.muted, fontSize: font.sm }}>
        {TX.fixOriginal(original)}
      </span>
      <ul
        aria-label={TX.fixLinesTitle}
        style={{ margin: `${space.xs}px 0`, paddingLeft: space.lg }}
      >
        {lines.reverse().map((l) => (
          <li key={l.key} style={{ fontSize: font.sm }}>
            {l.text}
            {l.local && (
              <span style={{ color: colors.muted }}> · {TX.fixLocal}</span>
            )}
          </li>
        ))}
      </ul>
    </div>
  );
}

/** PC 보관 기록 마지막 날 고치기(JUJ 12/04): 보관 원본은 그대로, 이 PC에 수정 줄 추가.
 *  저장 완료가 아니라 'Supabase 연결 대기'로 알린다. 모양은 KHS FixEnd와 같게 */
function HeldFixEnd({
  shipperId,
  h,
  onFixed,
}: {
  shipperId: string;
  h: HeldRecordDetail;
  onFixed: () => void;
}) {
  const [open, setOpen] = useState(false);
  const [date, setDate] = useState(h.valid_to ?? "");
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState("");
  const [error, setError] = useState<unknown>(null);
  const submit = async () => {
    if (!date) return;
    setBusy(true);
    setError(null);
    try {
      const out = await fixHeldRecordEnd(shipperId, h.key, date);
      if (out.ok) {
        setNote(TX.fixEndDoneLocal(out.valid_to ?? date));
        setOpen(false);
        onFixed();
      } else setNote(out.reason ?? "");
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  };
  return (
    <div style={{ marginTop: space.xs }}>
      <FixLines
        original={h.valid_to_original ?? null}
        fixes={h.valid_to_fixes ?? []}
      />
      {!open ? (
        <Button small onClick={() => setOpen(true)}>
          {TX.fixEnd}
        </Button>
      ) : (
        <span
          style={{
            display: "inline-flex",
            gap: space.xs,
            alignItems: "center",
            flexWrap: "wrap",
          }}
        >
          <input
            type="date"
            value={date}
            required
            aria-label={TX.fixEnd}
            onChange={(e) => setDate(e.target.value)}
            disabled={busy}
            style={{ padding: 2, borderColor: colors.border }}
          />
          <Button
            small
            variant="primary"
            onClick={() => void submit()}
            disabled={busy || !date}
          >
            {TX.fixEndSave}
          </Button>
          <Button small onClick={() => setOpen(false)} disabled={busy}>
            ✕
          </Button>
          <span style={{ color: colors.muted, fontSize: font.sm }}>
            {TX.fixHeldHelp}
          </span>
        </span>
      )}
      {note && <Notice>{note}</Notice>}
      {error !== null && <ErrorLine error={error} />}
    </div>
  );
}

/** 마지막 날 고치기(HS 결정 12/04): 원래 기록은 두고 수정 한 줄을 추가. 수정 이력도 보인다 */
function FixEnd({
  shipperId,
  v,
  onFixed,
}: {
  shipperId: string;
  v: RuleVersionDetail;
  onFixed: () => void;
}) {
  const [open, setOpen] = useState(false);
  const [date, setDate] = useState(v.valid_to ?? "");
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState("");
  const [error, setError] = useState<unknown>(null);
  const fixes = v.valid_to_fixes ?? [];
  const submit = async () => {
    if (!date) return;
    setBusy(true);
    setError(null);
    try {
      const out = await fixRuleVersionEnd(shipperId, v.id, date);
      if (out.ok) {
        setNote(TX.fixEndDone(out.valid_to ?? date));
        setOpen(false);
        onFixed();
      } else setNote(out.reason ?? "");
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  };
  return (
    <div style={{ marginTop: space.xs }}>
      <FixLines original={v.valid_to_original ?? null} fixes={fixes} />
      {!open ? (
        <Button small onClick={() => setOpen(true)}>
          {TX.fixEnd}
        </Button>
      ) : (
        <span style={{ display: "inline-flex", gap: space.xs, alignItems: "center", flexWrap: "wrap" }}>
          <input
            type="date"
            value={date}
            required
            onChange={(e) => setDate(e.target.value)}
            disabled={busy}
            style={{ padding: 2, borderColor: colors.border }}
          />
          <Button small variant="primary" onClick={() => void submit()} disabled={busy || !date}>
            {TX.fixEndSave}
          </Button>
          <Button small onClick={() => setOpen(false)} disabled={busy}>
            ✕
          </Button>
          <span style={{ color: colors.muted, fontSize: font.sm }}>{TX.fixEndHelp}</span>
        </span>
      )}
      {note && <Notice>{note}</Notice>}
      {error !== null && <ErrorLine error={error} />}
    </div>
  );
}

function PastView({
  v,
  shipperId,
  onFixed,
}: {
  v: RuleVersionDetail;
  shipperId: string;
  onFixed: () => void;
}) {
  return (
    <>
      <Card>
        <div
          style={{
            display: "flex",
            gap: space.sm,
            alignItems: "center",
            flexWrap: "wrap",
          }}
        >
          <Badge tone="neutral">{TX.pastBadge}</Badge>
          <strong>{v.name}</strong>
        </div>
        <p style={{ margin: `${space.sm}px 0 0` }}>
          {TX.period}: {TX.periodValue(v.valid_from, v.valid_to)} ·{" "}
          {TX.recordedAt}: {v.created_at}
        </p>
        <FixEnd key={`${v.id}:${v.valid_to ?? ""}`} shipperId={shipperId} v={v} onFixed={onFixed} />
        <p
          style={{
            margin: `${space.xs}px 0 0`,
            color: colors.muted,
            fontSize: font.sm,
          }}
        >
          {TX.savedRemoteNote}
        </p>
        <h4 style={{ margin: `${space.md}px 0 ${space.xs}px` }}>
          {TX.changedTitle}
        </h4>
        <Changes changed={v.changed ?? []} />
        <RulesList title={TX.rulesTitle} rules={v.rules ?? {}} />
      </Card>
      <div style={{ marginTop: space.md }}>
        <SnapshotTables snap={v.snapshot ?? null} />
      </div>
    </>
  );
}

function HeldView({
  h,
  shipperId,
  onFixed,
}: {
  h: HeldRecordDetail;
  shipperId: string;
  onFixed: () => void;
}) {
  return (
    <>
      <Card>
        <div
          style={{
            display: "flex",
            gap: space.sm,
            alignItems: "center",
            flexWrap: "wrap",
          }}
        >
          <Badge tone="needInput">{TX.heldBadge}</Badge>
          {h.pseudonym && <strong>{h.pseudonym}</strong>}
          {h.reasons.map((r) => (
            <Badge key={r} tone="neutral">
              {TX.heldReasons[r] ?? r}
            </Badge>
          ))}
        </div>
        <p style={{ margin: `${space.sm}px 0 0` }}>
          {TX.period}: {TX.periodFull(h.started_at, h.valid_to)} ·{" "}
          {TX.recordedAt}: {h.held_at}
        </p>
        <HeldFixEnd
          key={`${h.key}:${h.valid_to ?? ""}`}
          shipperId={shipperId}
          h={h}
          onFixed={onFixed}
        />
        <p
          style={{
            margin: `${space.xs}px 0 0`,
            color: colors.muted,
            fontSize: font.sm,
          }}
        >
          {TX.heldNote}
        </p>
        <h4 style={{ margin: `${space.md}px 0 ${space.xs}px` }}>
          {TX.changedTitle}
        </h4>
        <Changes changed={h.changed ?? []} />
        <RulesList title={TX.rulesTitle} rules={h.rules ?? {}} />
      </Card>
      <div style={{ marginTop: space.md }}>
        <SnapshotTables snap={h.snapshot ?? null} />
      </div>
    </>
  );
}

function CurrentView({ c }: { c: CurrentRuleView }) {
  return (
    <>
      <Card>
        <div
          style={{
            display: "flex",
            gap: space.sm,
            alignItems: "center",
            flexWrap: "wrap",
          }}
        >
          <Badge tone="info">{TX.currentBadge}</Badge>
          <span>{TX.currentSince(c.rules_since)}</span>
        </div>
        <RulesList title={TX.rulesTitleCurrent} rules={c.rules} />
      </Card>
      <div style={{ marginTop: space.md }}>
        {c.status !== "ok" && c.message && (
          <Notice tone="warn">{c.message}</Notice>
        )}
        <SnapshotTables snap={c.snapshot} />
      </div>
    </>
  );
}

export function RuleVersionViewer({ shipperId }: { shipperId: string }) {
  const [list, setList] = useState<Load<RuleVersionList>>({ state: "loading" });
  const [pick, setPick] = useState<Pick>("current");
  const [view, setView] = useState<Load<Shown>>({ state: "loading" });
  const [viewNote, setViewNote] = useState("");
  const seq = useRef(0); // 늦게 온 응답이 지금 고른 보기를 덮지 않게

  const loadList = useCallback(async () => {
    setList({ state: "loading" });
    try {
      setList({ state: "done", data: await listRuleVersions(shipperId) });
    } catch (e) {
      setList({ state: "error", error: e });
    }
  }, [shipperId]);

  const loadView = useCallback(async () => {
    const my = ++seq.current;
    setView({ state: "loading" });
    setViewNote("");
    try {
      if (pick === "current") {
        const c = await getCurrentRuleView(shipperId);
        if (my === seq.current)
          setView({ state: "done", data: { kind: "current", c } });
      } else if (typeof pick === "string") {
        const one = await getHeldRecord(shipperId, pick.slice("held:".length));
        if (my !== seq.current) return;
        if (one.status === "ok" && one.version)
          setView({ state: "done", data: { kind: "held", h: one.version } });
        else {
          setViewNote(one.message);
          setView({ state: "error", error: null });
        }
      } else {
        const one = await getRuleVersion(shipperId, pick);
        if (my !== seq.current) return;
        if (one.status === "ok" && one.version)
          setView({ state: "done", data: { kind: "past", v: one.version } });
        else {
          setViewNote(one.message);
          setView({ state: "error", error: null });
        }
      }
    } catch (e) {
      if (my === seq.current) setView({ state: "error", error: e });
    }
  }, [shipperId, pick]);

  useEffect(() => {
    setPick("current");
    void loadList();
  }, [loadList]);

  useEffect(() => {
    void loadView();
  }, [loadView]);

  const versions = list.state === "done" ? list.data.versions : [];
  const heldList = list.state === "done" ? (list.data.held ?? []) : [];

  return (
    <div>
      {list.state === "done" && list.data.pending_count > 0 && (
        <Notice tone="warn">{TX.pending(list.data.pending_count)}</Notice>
      )}
      {list.state === "error" && (
        <ErrorLine error={list.error} onRetry={() => void loadList()} />
      )}
      {list.state === "done" && list.data.status !== "ok" && (
        // 빈 목록·로그인 없음·신규 화주: 서버 안내 그대로(기록 없음으로 단정하지 않음)
        <Notice tone="warn">{list.data.message || TX.listLimit}</Notice>
      )}

      <div
        style={{
          display: "flex",
          gap: space.sm,
          alignItems: "center",
          margin: `${space.md}px 0`,
          flexWrap: "wrap",
        }}
      >
        <label style={{ display: "flex", gap: space.xs, alignItems: "center" }}>
          {TX.pickLabel}
          <select
            value={String(pick)}
            onChange={(e) => {
              const v = e.target.value;
              setPick(
                v === "current"
                  ? "current"
                  : v.startsWith("held:")
                    ? (v as `held:${string}`)
                    : Number(v),
              );
            }}
            style={{
              padding: space.xs,
              borderColor: colors.border,
              background: colors.bg,
              minWidth: 280,
            }}
          >
            <option value="current">{TX.current}</option>
            {versions.map((v) => (
              <option key={v.id} value={String(v.id)}>
                {TX.versionOption(v.version_no, v.name)}
              </option>
            ))}
            {heldList.length > 0 && (
              <optgroup label={TX.heldGroup}>
                {heldList.map((h) => (
                  <option key={h.key} value={`held:${h.key}`}>
                    {TX.heldOption(h.start_unknown, h.started_at, h.held_at)}
                  </option>
                ))}
              </optgroup>
            )}
          </select>
        </label>
        {list.state === "loading" && (
          <span style={{ color: colors.muted, fontSize: font.sm }}>…</span>
        )}
        <Button small onClick={() => void loadList()}>
          {TX.retry}
        </Button>
      </div>

      {view.state === "loading" && <Skeleton lines={6} />}
      {view.state === "error" &&
        (viewNote ? (
          <Notice tone="warn">{viewNote}</Notice>
        ) : (
          <ErrorLine error={view.error} onRetry={() => void loadView()} />
        ))}
      {view.state === "done" &&
        (view.data.kind === "current" ? (
          <CurrentView c={view.data.c} />
        ) : view.data.kind === "held" ? (
          <HeldView
            h={view.data.h}
            shipperId={shipperId}
            onFixed={() => {
              void loadList();
              void loadView();
            }}
          />
        ) : (
          <PastView
            v={view.data.v}
            shipperId={shipperId}
            onFixed={() => {
              void loadList();
              void loadView();
            }}
          />
        ))}
    </div>
  );
}
