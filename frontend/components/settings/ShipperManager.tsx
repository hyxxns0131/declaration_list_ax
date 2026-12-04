"use client";
// 화주관리 본문(공용): 왼쪽 화주 목록(＋ 추가) · 오른쪽 규칙 묶음(현품사진·재질 순서·드라이브 자동 표시 포함) · 시험 실행 · 저장 · 삭제.
// 규칙 설정 페이지(/settings/rules)와 사이드바 화주 목록의 [⚙ 화주설정] 팝업이 같이 쓴다(피드백 12/02·12/03). 담당: JUJ
// shipperId를 주면 '한 화주 모드': 그 화주만 보이고(왼쪽 목록 없음) 공통 작업 화주는 바꾸지 않는다. 삭제하면 onDeleted.
import { useCallback, useEffect, useState } from "react";

import { DryRunCompare } from "@/components/settings/DryRunCompare";
import { NewShipperDialog } from "@/components/settings/NewShipperDialog";
import { RuleGroups } from "@/components/settings/RuleGroups";
import { DEFAULT_SHIPPERS } from "@/components/settings/ShipperPicker";
import { ShipperList } from "@/components/settings/ShipperList";
import { Button } from "@/components/ui/Button";
import { Card } from "@/components/ui/Card";
import { Modal } from "@/components/ui/Modal";
import { ErrorLine, Notice, Skeleton } from "@/components/ui/StateBox";
import { colors, font, space } from "@/components/ui/tokens";
import { SHIPPER_KEY, forgetShipper, notifyShippersChanged, rememberShipper } from "@/lib/hooks/useShipper";
import {
  deleteShipper,
  dryRun,
  getRules,
  getShipper,
  getUnconfirmed,
  listShippers,
  saveShipper,
} from "@/lib/api/settings";

/** 오늘(이 PC 시간대) YYYY-MM-DD */
function todayIso(): string {
  const d = new Date();
  const p = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}`;
}
import { SETTINGS } from "@/lib/text/settings";
import type { Shipper } from "@/lib/types/core";
import type { Catalog, DryRunOut, RuleValue, ShipperException, ShipperValues } from "@/lib/types/settings";

const P = SETTINGS.pick;

export function ShipperManager({
  onDirtyChange,
  shipperId,
  onDeleted,
}: {
  onDirtyChange?: (dirty: boolean) => void;
  /** 한 화주 모드: 이 화주의 설정만 연다(공통 작업 화주는 그대로) */
  shipperId?: string;
  /** 한 화주 모드에서 그 화주를 삭제한 뒤(팝업 닫기 등) */
  onDeleted?: (id: string) => void;
}) {
  const single = Boolean(shipperId);
  const [shippers, setShippers] = useState<Shipper[]>([]);
  const [current, setCurrent] = useState(shipperId ?? "");
  const [catalog, setCatalog] = useState<Catalog | null>(null);
  const [defaults, setDefaults] = useState<ShipperValues>({});
  const [saved, setSaved] = useState<ShipperValues | null>(null);
  const [values, setValues] = useState<ShipperValues | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState<"" | "save" | "dry" | "delete">("");
  const [msg, setMsg] = useState("");
  // 지금 규칙 기간의 마지막 날(규칙 버전 기록용, 필수 · 기본 오늘, HS 결정 12/04). 화주를 바꾸면 오늘로
  const [validTo, setValidTo] = useState(todayIso());
  useEffect(() => setValidTo(todayIso()), [current]);
  const [dry, setDry] = useState<DryRunOut | null>(null);
  const [adding, setAdding] = useState(false);
  const [added, setAdded] = useState(""); // 등록 완료 문구(다른 화주를 고르면 지움)
  const [removing, setRemoving] = useState(false);
  const [removeError, setRemoveError] = useState<unknown>(null);

  const dirty = values !== null && saved !== null && JSON.stringify(values) !== JSON.stringify(saved);

  useEffect(() => {
    onDirtyChange?.(dirty);
  }, [dirty, onDirtyChange]);

  const loadList = useCallback(async (pick?: string) => {
    try {
      const list = await listShippers();
      setShippers(list);
      const saved = window.localStorage.getItem(SHIPPER_KEY);
      const remembered = list.find((x) => x.shipper_id === saved)?.shipper_id;
      if (single) return; // 한 화주 모드: 열린 화주를 바꾸지 않는다(이름만 목록에서 찾음)
      setCurrent((cur) => {
        const keep = cur && list.some((x) => x.shipper_id === cur) ? cur : "";
        return pick ?? (keep || remembered || list[0]?.shipper_id || "");
      });
    } catch (e) {
      setError(e);
    }
  }, [single]);

  useEffect(() => {
    getRules()
      .then((r) => {
        setCatalog(r.catalog);
        setDefaults(r.default);
      })
      .catch(setError);
    void loadList();
  }, [loadList]);

  useEffect(() => {
    if (!current) return;
    setValues(null);
    setMsg("");
    getShipper(current)
      .then((d) => {
        setSaved(d.settings);
        setValues(d.settings);
      })
      .catch(setError);
  }, [current]);

  useEffect(() => {
    const warn = (e: BeforeUnloadEvent) => {
      if (dirty) e.preventDefault();
    };
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [dirty]);

  const pick = (id: string) => {
    if (dirty && !window.confirm(SETTINGS.leaveConfirm)) return;
    setAdded("");
    setCurrent(id);
    rememberShipper(id); // 모든 탭이 같은 화주(useShipper)
  };

  const openAdd = () => {
    if (dirty && !window.confirm(SETTINGS.leaveConfirm)) return; // 등록 뒤 새 화주로 바뀌므로 먼저 묻는다
    setAdding(true);
  };

  const onCreated = async (id: string) => {
    setAdding(false);
    await loadList(id); // 목록 다시 읽고 새 화주를 고른다 → 오른쪽에 기본 규칙
    rememberShipper(id); // 다른 탭도 같은 화주
    setAdded(id);
  };

  const change = (key: string, value: RuleValue, exception?: ShipperException) => {
    // 최신 값 기준으로 고친다: 한 번에 여러 키를 바꿔도(실적 구분 기준 드롭다운 = 키 2개) 앞의 변경이 사라지지 않게
    setValues((prev) => {
      if (!prev) return prev;
      const next: ShipperValues = { ...prev, [key]: value };
      if (exception) {
        const list = (Array.isArray(prev.exceptions) ? prev.exceptions : []) as ShipperException[];
        next.exceptions = [...list.filter((e) => e.key !== key), exception];
      }
      return next;
    });
  };

  const editable = (v: ShipperValues): ShipperValues => {
    const keys = new Set([...(catalog?.groups.flatMap((g) => g.rules.map((r) => r.key)) ?? []), ...(catalog?.meta_keys ?? [])]);
    return Object.fromEntries(Object.entries(v).filter(([k]) => keys.has(k) && k !== "group_by_maker"));
  };

  const save = async () => {
    if (!values) return;
    if (!validTo) {
      setMsg(SETTINGS.ruleVersion.endRequired);
      return;
    }
    setBusy("save");
    setError(null);
    try {
      // 확정 안 된 행이 있으면 먼저 묻는다: 기록엔 확인함·승인 행만 들어간다(HS 결정 12/04 (가))
      const un = await getUnconfirmed(current);
      if (un.count > 0 && !window.confirm(SETTINGS.ruleVersion.unconfirmedAsk(un.count, un.total))) return;
      const out = await saveShipper(current, editable(values), validTo);
      setSaved(out.settings);
      setValues(out.settings);
      const rv = out.rule_version;
      const versionNote =
        !rv || rv.status === "unchanged"
          ? ""
          : rv.status === "saved"
            ? SETTINGS.ruleVersion.saved(rv.version_no)
            : rv.status === "queued"
              ? SETTINGS.ruleVersion.queued(rv.message)
              : rv.status === "held"
                ? SETTINGS.ruleVersion.held(rv.message)
                : SETTINGS.ruleVersion.other(rv.message);
      if (rv && rv.status !== "unchanged") setValidTo(todayIso()); // 기록에 들어갔으면 다음 기간은 다시 오늘부터
      setMsg([SETTINGS.saved(Boolean(rv && rv.status !== "unchanged")), versionNote].filter(Boolean).join(" "));
      await loadList(current);
    } catch (e) {
      setError(e); // 입력값은 지우지 않는다(DESIGN 7장)
    } finally {
      setBusy("");
    }
  };

  const runDry = async () => {
    if (!values) return;
    setBusy("dry");
    setError(null);
    try {
      setDry(await dryRun(current, editable(values)));
    } catch (e) {
      setError(e);
    } finally {
      setBusy("");
    }
  };

  const openRemove = () => {
    if (dirty && !window.confirm(SETTINGS.leaveConfirm)) return;
    setRemoveError(null); // 새로 여는 삭제 창에 이전 오류를 남기지 않는다
    setRemoving(true);
  };

  const remove = async () => {
    const gone = current;
    const goneName = name;
    setBusy("delete");
    setRemoveError(null);
    try {
      await deleteShipper(gone);
      setRemoving(false);
      if (window.localStorage.getItem(SHIPPER_KEY) === gone) forgetShipper(); // 작업 중이던 화주면 선택을 지운다
      else notifyShippersChanged(); // 사이드바 등 공통 화주 목록을 바로 다시 읽게
      if (single) {
        onDeleted?.(gone);
        return;
      }
      setCurrent("");
      setAdded("");
      await loadList();
      setMsg(P.removed(goneName));
    } catch (e) {
      setRemoveError(e);
    } finally {
      setBusy("");
    }
  };

  const name = shippers.find((s) => s.shipper_id === current)?.display_name ?? current;
  const locked = DEFAULT_SHIPPERS.includes(current.toUpperCase());

  return (
    <>
      <div style={{ display: "flex", flexWrap: "wrap", gap: space.lg - 4, alignItems: "flex-start" }}>
        {!single && (
          <div style={{ flex: "0 0 210px", maxWidth: "100%" }}>
            <ShipperList shippers={shippers} current={current} onPick={pick} onAdd={openAdd} />
          </div>
        )}
        <div style={{ flex: "1 1 480px", minWidth: 0 }}>
          <Card>
            <div
              style={{
                display: "flex",
                alignItems: "center",
                gap: space.sm,
                flexWrap: "wrap",
                marginBottom: space.md,
              }}
            >
              <h2 style={{ margin: 0, fontSize: font.xl, fontWeight: 700, color: colors.text, minWidth: 0 }}>{name}</h2>
              <div style={{ marginLeft: "auto", display: "flex", gap: space.sm, alignItems: "center", flexWrap: "wrap" }}>
                {dirty && <span style={{ color: colors.edited, fontSize: font.sm }}>✎ {SETTINGS.unsaved}</span>}
                {current && (
                  <Button
                    variant="danger"
                    onClick={openRemove}
                    disabled={locked || busy !== ""}
                    title={locked ? P.defaultLocked : undefined}
                  >
                    {P.remove}
                  </Button>
                )}
                <label
                  title={SETTINGS.ruleVersion.endHelp}
                  style={{ display: "flex", alignItems: "center", gap: space.xs, fontSize: font.sm, color: colors.muted }}
                >
                  {SETTINGS.ruleVersion.endLabel}
                  <input
                    type="date"
                    value={validTo}
                    required
                    onChange={(e) => setValidTo(e.target.value)}
                    disabled={busy !== ""}
                    style={{ padding: 2, borderColor: colors.border }}
                  />
                </label>
                <Button onClick={runDry} disabled={!values || busy !== ""}>
                  {busy === "dry" ? SETTINGS.running : SETTINGS.dryRun}
                </Button>
                <Button
                  variant="primary"
                  onClick={save}
                  disabled={!dirty || busy !== ""}
                  style={dirty ? { boxShadow: `0 0 0 3px ${colors.primarySoft}` } : undefined}
                >
                  {busy === "save" ? "저장 중…" : SETTINGS.save}
                </Button>
              </div>
            </div>
            {error !== null && <ErrorLine error={error} />}
            {added && added === current && <Notice>{P.added(name)}</Notice>}
            {msg && <Notice>{msg}</Notice>}
            {(!catalog || !values) && error === null && <Skeleton lines={6} />}
            {catalog && values && <RuleGroups catalog={catalog} values={values} defaults={defaults} onChange={change} />}
          </Card>
        </div>
      </div>
      {dry && <DryRunCompare result={dry} onClose={() => setDry(null)} />}
      {adding && <NewShipperDialog onClose={() => setAdding(false)} onCreated={(id) => void onCreated(id)} />}
      {removing && (
        <Modal
          title={P.removeTitle}
          onClose={() => setRemoving(false)}
          width={440}
          footer={
            <>
              <Button onClick={() => setRemoving(false)}>{SETTINGS.newShipper.cancel}</Button>
              <Button variant="danger" onClick={() => void remove()} disabled={busy !== ""}>
                {busy === "delete" ? P.removing : P.remove}
              </Button>
            </>
          }
        >
          <p style={{ marginTop: 0, fontWeight: 600 }}>{P.removeAsk(name)}</p>
          <p style={{ fontSize: font.sm, color: colors.muted }}>{P.removeNote}</p>
          {removeError !== null && <ErrorLine error={removeError} />}
        </Modal>
      )}
    </>
  );
}
