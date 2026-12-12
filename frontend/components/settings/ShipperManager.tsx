"use client";
// 화주관리 본문(공용): 왼쪽 화주 목록(＋ 추가) · 오른쪽 규칙 묶음(현품사진·재질 순서·드라이브 자동 표시 포함) · 시험 실행 · 저장 · 삭제.
// 규칙 설정 페이지(/settings/rules)와 사이드바 화주 목록의 [⚙ 화주설정] 팝업이 같이 쓴다(피드백 12/02·12/03). 담당: JUJ
// shipperId를 주면 '한 화주 모드': 그 화주만 보이고(왼쪽 목록 없음) 공통 작업 화주는 바꾸지 않는다. 삭제하면 onDeleted.
import { useCallback, useEffect, useRef, useState } from "react";

import { changeRows, type ChangeRow } from "@/components/settings/changeRows";
import { forget as forgetDriveFolder } from "@/components/settings/driveFolderCache";
import { DryRunCompare } from "@/components/settings/DryRunCompare";
import { NewShipperDialog } from "@/components/settings/NewShipperDialog";
import { DriveOpenButton } from "@/components/settings/DriveOpenButton";
import { notifyFirstImport } from "@/components/review/useListSteps";
import { FirstQuestions } from "@/components/settings/FirstQuestions";
import { RuleGroups } from "@/components/settings/RuleGroups";
import { SaveConfirmDialog, type Unconfirmed } from "@/components/settings/SaveConfirmDialog";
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
  firstImport,
  getFirstSetup,
  uploadFirstDocs,
  getUnconfirmed,
  listShippers,
  saveShipper,
  type FirstSetup,
} from "@/lib/api/settings";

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
  const [saveCount, setSaveCount] = useState(0);
  const [catalog, setCatalog] = useState<Catalog | null>(null);
  const [defaults, setDefaults] = useState<ShipperValues>({});
  const [shipperDefaults, setShipperDefaults] = useState<ShipperValues | null>(null); // 선택 화주의 저장소 기본(12/08)
  const [saved, setSaved] = useState<ShipperValues | null>(null);
  const [values, setValues] = useState<ShipperValues | null>(null);
  // 아직 고르지 않은 규칙 키(새 화주 12/08). 값을 바꾸면 그 키는 빠진다. 저장할 때 같이 보낸다
  const [savedUnset, setSavedUnset] = useState<string[]>([]);
  const [unset, setUnset] = useState<string[]>([]);
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState<"" | "open" | "save" | "dry" | "delete">("");
  const [msg, setMsg] = useState("");
  // 저장 확인 팝업(회의 결정 12/05). 팝업에 보인 설정(settings)을 그대로 한 번만 저장한다. 종료일 입력 없음(날짜는 서버 자동)
  const [confirm, setConfirm] = useState<{
    shipperId: string;
    name: string;
    settings: ShipperValues;
    unset: string[];
    rows: ChangeRow[];
    unconfirmed: Unconfirmed;
  } | null>(null);
  const [confirmError, setConfirmError] = useState<unknown>(null);
  const applying = useRef(false); // 중복 클릭 막기(상태 갱신 전에 두 번 눌러도 저장은 한 번)
  const [dry, setDry] = useState<DryRunOut | null>(null);
  const [adding, setAdding] = useState(false);
  const [aiAdding, setAiAdding] = useState(false); // 'AI로 화주 설정하기' 창(일반 화주 추가와 따로, HS 12/12)
  const [importNote, setImportNote] = useState<{ tone: "info" | "warn"; text: string } | null>(null);
  const [added, setAdded] = useState(""); // 등록 완료 문구(다른 화주를 고르면 지움)
  const [removing, setRemoving] = useState(false);
  const [removeError, setRemoveError] = useState<unknown>(null);
  // 새 화주 첫 선적서류 AI 추천(12/12, KHS): 화주별 결과 · 초록으로 미리 채운 키(→ 근거). 사람이 바꾸면 빠진다(파랑)
  const [first, setFirst] = useState<{ id: string; data: FirstSetup } | null>(null);
  const [aiKeys, setAiKeys] = useState<Record<string, string>>({});
  const [commonKeys, setCommonKeys] = useState<Record<string, string>>({}); // 공통 값으로 미리 채운 키(회색)
  const prefilled = useRef(""); // 이 화주의 이 불러오기에 AI 값을 이미 채웠는지(다시 그려도 두 번 채우지 않게)
  // 화주 설정을 서버에서 불러온 횟수. 불러오기가 두 번 끝나면(개발 모드 이중 실행·늦게 온 응답) 두 번째가 채운 값을 덮으므로
  // 불러올 때마다 다시 채운다(12/12 HS "초록 표시만 있고 체크가 안 됨" 수정)
  const [loadSeq, setLoadSeq] = useState(0);
  const [firstFiles, setFirstFiles] = useState<File[]>([]);
  const [firstBusy, setFirstBusy] = useState(false);
  const [firstError, setFirstError] = useState<unknown>(null);
  // AI로 화주 설정하기에서 첫 서류 처리가 실패한 화주만: 화주 설정에서 첫 선적서류를 다시 올린다(12/12)
  const runFirstDocs = async () => {
    if (!current || firstFiles.length === 0 || firstBusy) return;
    setFirstBusy(true);
    setFirstError(null);
    try {
      const out = await uploadFirstDocs(current, firstFiles);
      prefilled.current = ""; // 새 추천으로 다시 채운다
      setFirst({ id: current, data: out.setup });
      setFirstFiles([]);
    } catch (e) {
      setFirstError(e);
    } finally {
      setFirstBusy(false);
    }
  };

  const dirty =
    values !== null &&
    saved !== null &&
    (JSON.stringify(values) !== JSON.stringify(saved) || JSON.stringify(unset) !== JSON.stringify(savedUnset));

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

  const loadFirst = useCallback((id: string) => {
    getFirstSetup(id)
      .then((data) => setFirst({ id, data }))
      .catch(() => setFirst(null)); // 못 읽어도 화주 설정은 그대로 쓴다
  }, []);

  useEffect(() => {
    if (!current) return;
    setFirst(null);
    setAiKeys({});
    setCommonKeys({});
    prefilled.current = "";
    setImportNote(null);
    loadFirst(current);
  }, [current, loadFirst]);

  // 첫 선적서류를 읽는 중이면 몇 초마다 다시 물어 끝나는 대로 채운다(창을 닫고 와도, 12/12 HS)
  const firstReading = Boolean(first?.id === current && first.data.reading);
  useEffect(() => {
    if (!firstReading || !current) return;
    const t = window.setInterval(() => {
      prefilled.current = ""; // 읽기가 끝나면 새 추천으로 채운다
      loadFirst(current);
    }, 4000);
    return () => window.clearInterval(t);
  }, [firstReading, current, loadFirst]);

  // AI 흐름 화주: 저장으로 규칙이 다 정해지면 첫 선적서류 → 검역 리스트 첫 선적 건 → 드라이브 '처리완료'(기존 가져오기 로직)
  // 창을 닫아도 계속 돈다. 진행·결과는 검역 신고 리스트 화면에도 알린다(끝나면 그 화면이 표를 다시 읽음)
  const importFirst = async (id: string) => {
    setImportNote({ tone: "info", text: SETTINGS.first.importing });
    notifyFirstImport({ shipperId: id, state: "start", text: SETTINGS.first.importing });
    try {
      const out = await firstImport(id);
      if (out.status === "done" || out.status === "already") {
        const text = SETTINGS.first.imported(out.bl_no, out.rows, out.archived === "moved");
        setImportNote({ tone: "info", text });
        notifyFirstImport({ shipperId: id, state: "done", text });
      } else {
        const text =
          out.status === "incomplete" ? SETTINGS.first.importNotYet : SETTINGS.first.importFailed("reason" in out ? out.reason : "");
        setImportNote({ tone: "warn", text });
        notifyFirstImport({ shipperId: id, state: "failed", text });
      }
    } catch (e) {
      const text = SETTINGS.first.importFailed(e instanceof Error ? e.message : String(e));
      setImportNote({ tone: "warn", text });
      notifyFirstImport({ shipperId: id, state: "failed", text });
    }
    loadFirst(id);
  };

  // AI 추천(확신 높음, 아직 안 고른 키)을 편집 값으로 미리 채운다 = 초록. 저장 전까지 설정 파일에는 없다(AGENTS 0-5)
  useEffect(() => {
    const mark = `${current}:${loadSeq}`;
    if (!first || first.id !== current || !first.data.ai_flow || !saved || prefilled.current === mark) return;
    prefilled.current = mark;
    const pick = Object.entries(first.data.ai).filter(([k]) => savedUnset.includes(k));
    const base = Object.entries(first.data.common ?? {}).filter(([k]) => savedUnset.includes(k) && !(k in first.data.ai));
    const all = [...pick, ...base];
    if (all.length === 0) return;
    setValues((prev) => (prev ? { ...prev, ...Object.fromEntries(all.map(([k, v]) => [k, v.value])) } : prev));
    setUnset((prev) => prev.filter((k) => !all.some(([p]) => p === k)));
    setAiKeys(Object.fromEntries(pick.map(([k, v]) => [k, v.evidence])));
    setCommonKeys(Object.fromEntries(base.map(([k, v]) => [k, v.evidence])));
  }, [first, current, saved, savedUnset, loadSeq]);

  useEffect(() => {
    if (!current) return;
    setValues(null);
    setShipperDefaults(null);
    setMsg("");
    getShipper(current)
      .then((d) => {
        setSaved(d.settings);
        setValues(d.settings);
        setSavedUnset(d.unset_keys ?? []);
        setUnset(d.unset_keys ?? []);
        setShipperDefaults(d.shipper_default ?? null);
        setLoadSeq((n) => n + 1); // 불러온 값 위에 AI·공통 값을 다시 채운다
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

  const openAiAdd = () => {
    if (dirty && !window.confirm(SETTINGS.leaveConfirm)) return;
    setAiAdding(true);
  };

  const onCreated = async (id: string) => {
    setAdding(false);
    setAiAdding(false);
    await loadList(id); // 목록 다시 읽고 새 화주를 고른다 → 오른쪽에 기본 규칙
    rememberShipper(id); // 다른 탭도 같은 화주
    setAdded(id);
  };

  const change = (key: string, value: RuleValue, exception?: ShipperException) => {
    setAiKeys((prev) => {
      if (!(key in prev)) return prev;
      const next = { ...prev };
      delete next[key]; // 사람이 바꾼 칸은 AI 추천이 아니다(초록 → 파랑)
      return next;
    });
    setCommonKeys((prev) => {
      if (!(key in prev)) return prev;
      const next = { ...prev };
      delete next[key]; // 공통 값을 바꾸면 직접 고른 값(파랑)
      return next;
    });
    setUnset((prev) => (prev.includes(key) ? prev.filter((k) => k !== key) : prev)); // 고른 키는 미설정에서 뺀다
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
    // 신고 묶음 조건(group_by_maker 포함)도 그대로 보낸다(12/07부터 끌 수 있음)
    return Object.fromEntries(Object.entries(v).filter(([k]) => keys.has(k)));
  };

  // [저장]: 팝업만 연다(저장·버전 기록 없음). 확정 안 된 행 수는 읽기만 해서 같은 팝업에 경고로 넣는다(HS 결정 12/04 (가))
  const openConfirm = async () => {
    if (!values || !saved || !catalog || busy !== "") return;
    setBusy("open");
    setError(null);
    setConfirmError(null);
    let unconfirmed: Unconfirmed = null;
    try {
      const un = await getUnconfirmed(current);
      unconfirmed = un.count > 0 ? un : null;
    } catch {
      unconfirmed = "unknown";
    }
    setConfirm({
      shipperId: current,
      name,
      settings: editable(values),
      unset,
      rows: changeRows(catalog, saved, values, savedUnset, unset),
      unconfirmed,
    });
    setBusy("");
  };

  // 취소·닫기: 입력한 변경은 그대로 두고 저장하지 않는다
  const cancelConfirm = () => {
    if (applying.current) return;
    setConfirm(null);
    setConfirmError(null);
  };

  // [확인하고 적용]: 팝업에 보인 설정을 한 번만 저장. 실패하면 팝업을 두고 다시 시도할 수 있게
  const applyConfirmed = async () => {
    if (!confirm || applying.current) return;
    applying.current = true;
    setBusy("save");
    setConfirmError(null);
    try {
      const out = await saveShipper(confirm.shipperId, confirm.settings, confirm.unset);
      setConfirm(null);
      setSaved(out.settings);
      setValues(out.settings);
      setSavedUnset(out.unset_keys ?? []);
      setUnset(out.unset_keys ?? []);
      setAiKeys({}); // 저장 = 담당자가 확인함 → 초록·회색 없음
      setCommonKeys({});
      const sid = confirm.shipperId;
      if (first?.id === sid && first.data.ai_flow && first.data.has_docs && !first.data.imported) {
        // 규칙이 다 정해졌으면 첫 선적서류를 검역 리스트로(아니면 안내만)
        if ((out.unset_keys ?? []).length === 0) void importFirst(sid);
        else {
          setImportNote({ tone: "warn", text: SETTINGS.first.importNotYet });
          loadFirst(sid);
        }
      } else {
        loadFirst(sid); // 답한 질문은 카드에서 빠진다
      }
      setSaveCount((n) => n + 1); // 저장 성공 → 메모 칸을 보기 상태로(저장된 글을 줄바꿈 그대로)
      const rv = out.rule_version;
      const versionNote =
        !rv || rv.status === "unchanged"
          ? ""
          : rv.status === "saved"
            ? SETTINGS.ruleVersion.saved(rv.label)
            : rv.status === "queued"
              ? SETTINGS.ruleVersion.queued(rv.message)
              : rv.status === "held"
                ? SETTINGS.ruleVersion.held(rv.message, rv.label)
                : SETTINGS.ruleVersion.other(rv.message);
      // 행이 있는데 결과물을 남기지 못했으면(미설정) 성공 문구만 보이지 않게 맨 앞에 알린다(12/09)
      const missing =
        rv?.result_missing === "settings_incomplete" || rv?.result_missing === "snapshot_error"
          ? SETTINGS.ruleVersion.resultMissing
          : "";
      setMsg(
        [missing, SETTINGS.saved(Boolean(rv && rv.status !== "unchanged")), versionNote]
          .filter(Boolean)
          .join(" "),
      );
      await loadList(confirm.shipperId);
    } catch (e) {
      setConfirmError(e); // 입력값은 지우지 않는다(DESIGN 7장). 팝업에서 [다시 시도]
    } finally {
      applying.current = false;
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
      forgetDriveFolder(gone); // 지운 화주의 드라이브 목록 캐시도 버린다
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
            <ShipperList shippers={shippers} current={current} onPick={pick} onAdd={openAdd} onAiAdd={openAiAdd} />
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
              {/* 화주명 바로 오른쪽: 연결된 드라이브 폴더를 새 탭으로(12/10, 사이드바 📁에서 옮김). key = 화주 → 바뀌면 안내 초기화 */}
              {current && <DriveOpenButton key={current} shipperId={current} name={name} />}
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
                <Button onClick={runDry} disabled={!values || busy !== ""}>
                  {busy === "dry" ? SETTINGS.running : SETTINGS.dryRun}
                </Button>
                <Button
                  variant="primary"
                  onClick={() => void openConfirm()}
                  disabled={!dirty || busy !== ""}
                  style={dirty ? { boxShadow: `0 0 0 3px ${colors.primarySoft}` } : undefined}
                >
                  {busy === "save" ? SETTINGS.confirm.saving : busy === "open" ? SETTINGS.confirm.opening : SETTINGS.save}
                </Button>
              </div>
            </div>
            {error !== null && <ErrorLine error={error} />}
            {added && added === current && <Notice>{P.added(name)}</Notice>}
            {msg && <Notice>{msg}</Notice>}
            {catalog && values && unset.length > 0 && (
              <div role="status" style={{ marginBottom: space.md }}>
                <Notice>
                  <strong>{SETTINGS.pending.banner(unset.length)}</strong>
                  <br />
                  {SETTINGS.pending.bannerList}{" "}
                  {catalog.groups
                    .flatMap((g) => g.rules)
                    .filter((r) => unset.includes(r.key))
                    .map((r) => r.label)
                    .join(", ")}
                </Notice>
              </div>
            )}
            {first?.id === current && first.data.ai_flow && importNote && (
              <Notice tone={importNote.tone}>{importNote.text}</Notice>
            )}
            {firstReading && <Notice>{SETTINGS.first.readingInSettings}</Notice>}
            {first?.id === current && values && first.data.ai_flow && !first.data.has_docs && !first.data.reading && (
              <section
                aria-label={SETTINGS.first.retryTitle}
                style={{ border: `1px dashed ${colors.ok}`, borderRadius: 6, padding: space.md, marginBottom: space.md, background: colors.okSoft }}
              >
                <strong style={{ color: colors.ok }}>{SETTINGS.first.retryTitle}</strong>
                <div style={{ fontSize: font.sm, color: colors.muted, margin: `${space.xs}px 0` }}>{SETTINGS.first.retryHelp}</div>
                <div style={{ display: "flex", gap: space.sm, alignItems: "center", flexWrap: "wrap" }}>
                  <input
                    type="file"
                    multiple
                    accept=".xlsx,.xls,.pdf"
                    aria-label={SETTINGS.first.retryTitle}
                    onChange={(e) => setFirstFiles(Array.from(e.target.files ?? []))}
                    style={{ fontSize: font.sm }}
                  />
                  <Button variant="primary" small disabled={firstFiles.length === 0 || firstBusy} onClick={() => void runFirstDocs()}>
                    {firstBusy ? SETTINGS.first.retryRunning : SETTINGS.first.retryRun}
                  </Button>
                </div>
                {first.data.error && !firstBusy && (
                  <div role="alert" style={{ color: colors.mismatch, fontSize: font.sm, marginTop: space.xs }}>
                    {SETTINGS.first.readFailed(first.data.error)}
                  </div>
                )}
                {firstBusy && <Notice>{SETTINGS.first.working}</Notice>}
                {firstError !== null && <ErrorLine error={firstError} />}
              </section>
            )}
            {first?.id === current && values && first.data.ai_flow && (
              <FirstQuestions
                questions={first.data.questions.filter((q) => q.keys.some((k) => unset.includes(k)))}
                hidden={first.data.hidden}
                onAnswer={(vals) => {
                  for (const [k, v] of Object.entries(vals)) change(k, v);
                }}
              />
            )}
            {Object.keys(aiKeys).length + Object.keys(commonKeys).length > 0 && (
              <div role="status" data-testid="ai-banner" style={{ margin: `${space.sm}px 0 ${space.md}px`, fontSize: font.sm }}>
                <div
                  style={{
                    padding: `${space.xs + 2}px ${space.md}px`,
                    borderRadius: 4,
                    background: colors.okSoft,
                    color: colors.ok,
                  }}
                >
                  {SETTINGS.first.aiBanner(Object.keys(aiKeys).length, Object.keys(commonKeys).length)}
                </div>
                <div style={{ display: "flex", gap: space.md, marginTop: space.xs, color: colors.muted }}>
                  <span>
                    <span style={{ display: "inline-block", width: 10, height: 10, borderRadius: 2, background: colors.primary, marginRight: 4 }} />
                    {SETTINGS.first.legendUser}
                  </span>
                  <span>
                    <span style={{ display: "inline-block", width: 10, height: 10, borderRadius: 2, background: colors.ok, marginRight: 4 }} />
                    {SETTINGS.first.legendAi}
                  </span>
                  <span>
                    <span style={{ display: "inline-block", width: 10, height: 10, borderRadius: 2, background: colors.approved, marginRight: 4 }} />
                    {SETTINGS.first.legendCommon}
                  </span>
                </div>
              </div>
            )}
            {(!catalog || !values) && error === null && <Skeleton lines={6} />}
            {catalog && values && <RuleGroups catalog={catalog} values={values} defaults={defaults} shipperDefaults={shipperDefaults} onChange={change} unsaved={dirty} savedCount={saveCount} pendingKeys={unset} aiSuggested={aiKeys} commonSuggested={commonKeys} />}
          </Card>
        </div>
      </div>
      {dry && <DryRunCompare result={dry} onClose={() => setDry(null)} />}
      {confirm && (
        <SaveConfirmDialog
          shipperName={confirm.name}
          rows={confirm.rows}
          card={confirm.settings.color_skip_on_top === true}
          unconfirmed={confirm.unconfirmed}
          saving={busy === "save"}
          error={confirmError}
          onCancel={cancelConfirm}
          onConfirm={() => void applyConfirmed()}
        />
      )}
      {adding && <NewShipperDialog onClose={() => setAdding(false)} onCreated={(id) => void onCreated(id)} />}
      {aiAdding && (
        <NewShipperDialog ai onClose={() => setAiAdding(false)} onCreated={(id) => void onCreated(id)} />
      )}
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
