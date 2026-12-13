"use client";
// 규칙 묶음 4+1개(접수·행 구성·재질·실적·신고 묶음·제조사 코드) (DESIGN 7장). 이름·설명은 catalog에서. 담당: JUJ
// 묶음마다 흰 카드 + 규칙 사이 구분선, 재질 근거 순서는 세로 행(UI 개편 11/26). 규칙 값·로직은 그대로.
import { useState, type ReactNode } from "react";

import { DriveFolderAuto } from "@/components/settings/DriveFolderAuto";
import { FolderSearchCheck } from "@/components/settings/FolderSearchCheck";
import { PhotoSettings } from "@/components/settings/PhotoSettings";
import { ReferenceUpload } from "@/components/settings/ReferenceUpload";
import { ShipperNotes } from "@/components/settings/ShipperNotes";
import { SourceOrderList } from "@/components/settings/SourceOrderList";
import { SpecOverridesTable } from "@/components/settings/SpecOverridesTable";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { Modal } from "@/components/ui/Modal";
import { colors, font, radius, space } from "@/components/ui/tokens";
import { SETTINGS } from "@/lib/text/settings";
import type { Catalog, RuleDef, RuleValue, ShipperException, ShipperValues, SpecOverride } from "@/lib/types/settings";

/** catalog.combos: 기존 bool 규칙 여러 개를 한 칸(드롭다운)으로 묶어 보여 주는 표시 전용 묶음(새 설정 키 아님).
 *  예: 실적 구분 기준 = same_record_same_spec + color_check (DESIGN 7장, 12/04). 저장 값은 각 규칙 키 그대로. */
export interface RuleComboOption {
  label: string;
  values: Record<string, boolean>;
}
export interface RuleCombo {
  id: string;
  label: string;
  group: string;
  keys: string[];
  parts?: Record<string, string>;
  description: string;
  options: RuleComboOption[];
}
export type CatalogWithCombos = Catalog & { combos?: RuleCombo[] };

/** catalog allow_unset: 근거 없는 기본값 없이 '설정 필요'(null)로 시작하는 고르기 칸(예: 자료 폴더 검색 기준, 12/05).
 *  null은 저장할 수 있지만 화면에서 다시 고를 수는 없다(고른 뒤에는 선택지 중 하나). */
type UnsetRule = RuleDef & { allow_unset?: boolean; unset_label?: string };
const isUnset = (rule: RuleDef, v: RuleValue | undefined) =>
  Boolean((rule as UnsetRule).allow_unset) && (v === null || v === undefined);
const unsetLabel = (rule: RuleDef) => (rule as UnsetRule).unset_label ?? SETTINGS.unsetFallback;
/** 고르기 칸의 '선택해 주세요' 자리 값(선택지 값과 겹치지 않게) */
const PENDING = "__pending__";

/** 미설정 규칙을 '직접 고른 빈 값'으로 정하는 버튼의 값·문구. 고르기·순서는 직접 골라야 해서 버튼이 없다 */
function emptyChoice(rule: RuleDef): { value: RuleValue; label: string } | null {
  if (rule.type === "bool") return { value: false, label: SETTINGS.pending.off };
  if (rule.type === "multi" || rule.type === "select_list" || rule.type === "spec_overrides")
    return { value: [], label: SETTINGS.pending.none };
  if (rule.type === "int") return { value: null, label: SETTINGS.pending.blank };
  if (rule.type === "text") return { value: "", label: SETTINGS.pending.blank };
  return null;
}

/** 화면 배치 스위치(화주 설정 파일 color_skip_on_top, A사 12/08): 맨 위 '화주 특이사항' 카드에 ② 색상 비교를 둔다 */
export const colorOnTop = (values: ShipperValues) => values.color_skip_on_top === true;

/** 이 화주에게 보일 묶음. color_skip_on_top이면 color_check를 묶음에서 빼고(색상 끔 선택지만, 색상 부분 없이) —
 *  맨 위 체크박스 하나로만 바꾸게(같은 값 두 곳 입력 방지). 아니면 catalog 그대로(B사·새 화주: 4개 선택지). */
export function combosFor(catalog: Catalog, values: ShipperValues): RuleCombo[] {
  const combos = (catalog as CatalogWithCombos).combos ?? [];
  if (!colorOnTop(values)) return combos;
  return combos
    .map((c) =>
      !c.keys.includes("color_check")
        ? c
        : {
            ...c,
            keys: c.keys.filter((k) => k !== "color_check"),
            description: `${c.description} ${SETTINGS.colorSkip.comboNote}`,
            options: c.options
              .filter((o) => o.values.color_check === false)
              .map((o) => ({
                label: o.label,
                values: Object.fromEntries(Object.entries(o.values).filter(([k]) => k !== "color_check")),
              })),
          },
    )
    .filter((c) => c.keys.length > 0);
}

/** 지금 값에 맞는 선택지 번호. 값이 켬/끔이 아니거나 맞는 선택지가 없으면 -1 */
export function comboIndex(combo: RuleCombo, values: ShipperValues): number {
  if (!combo.keys.every((k) => typeof values[k] === "boolean")) return -1;
  return combo.options.findIndex((o) => combo.keys.every((k) => values[k] === o.values[k]));
}

function ComboRow({
  combo,
  rules,
  values,
  defaults,
  onPick,
  pending = false,
  ai,
  common,
}: {
  combo: RuleCombo;
  rules: RuleDef[];
  values: ShipperValues;
  defaults: ShipperValues;
  onPick: (rule: RuleDef, v: boolean) => void;
  /** 묶음 안 규칙이 하나라도 미설정(새 화주 12/08) */
  pending?: boolean;
  /** AI 추천 근거(12/12) */
  ai?: string;
  common?: string;
}) {
  const idx = pending ? -1 : comboIndex(combo, values);
  const differs = !pending && combo.keys.some((k) => JSON.stringify(values[k]) !== JSON.stringify(defaults[k]));
  const pick = (i: number) => {
    const opt = combo.options[i];
    if (!opt) return;
    for (const k of combo.keys) {
      const rule = rules.find((r) => r.key === k);
      if (rule && (pending || values[k] !== opt.values[k])) onPick(rule, opt.values[k]);
    }
  };
  return (
    <Row ai={ai} common={common}>
      <div style={{ display: "flex", alignItems: "center", gap: space.sm, flexWrap: "wrap" }}>
        <span>{combo.label}</span>
        <select value={idx} onChange={(e) => pick(Number(e.target.value))} aria-label={combo.label}>
          {idx < 0 && (
            <option value={-1} disabled>
              {pending ? SETTINGS.pending.placeholder : SETTINGS.comboUnknown}
            </option>
          )}
          {combo.options.map((o, i) => (
            <option key={o.label} value={i}>
              {o.label}
            </option>
          ))}
        </select>
        {pending && <Badge tone="needCheck">{SETTINGS.pending.badge}</Badge>}
        {differs && <Badge tone="info">{SETTINGS.differs}</Badge>}
      </div>
      <Note>{combo.description}</Note>
      {combo.keys.map((k) =>
        SETTINGS.effects[k] ? (
          <Note key={k} tone="effect">
            {SETTINGS.effectLabel} {SETTINGS.comboEffect(combo.parts?.[k] ?? k, SETTINGS.effects[k])}
          </Note>
        ) : null,
      )}
    </Row>
  );
}

function RuleInput({
  rule,
  value,
  onChange,
  shipperDefault,
  pending = false,
}: {
  rule: RuleDef;
  value: RuleValue;
  onChange: (v: RuleValue) => void;
  /** 선택 화주의 저장소 기본값(이 규칙 키). 근거 순서 '기본 순서로 돌아가기'에 쓴다 */
  shipperDefault?: RuleValue;
  /** 아직 고르지 않음(새 화주 12/08): 선택 없음·'선택해 주세요'·빈칸으로 보인다 */
  pending?: boolean;
}) {
  if (rule.type === "bool") {
    return (
      <input
        type="checkbox"
        disabled={rule.fixed}
        checked={rule.fixed ? true : Boolean(value)}
        onChange={(e) => onChange(e.target.checked)}
        aria-label={rule.label}
      />
    );
  }
  if (rule.type === "int") {
    return (
      <input
        type="number"
        min={1}
        value={typeof value === "number" ? value : ""}
        placeholder={pending ? "" : SETTINGS.noLimit}
        onChange={(e) => onChange(e.target.value === "" ? null : Number(e.target.value))}
        style={{ width: 90, padding: 2 }}
        aria-label={rule.label}
      />
    );
  }
  if (rule.type === "select") {
    return (
      <select
        value={pending ? PENDING : value === null || value === undefined ? "" : String(value)}
        onChange={(e) => onChange(e.target.value === "" ? null : e.target.value)}
        aria-label={rule.label}
      >
        {pending && (
          <option value={PENDING} disabled>
            {SETTINGS.pending.placeholder}
          </option>
        )}
        {!pending && (rule as UnsetRule).allow_unset && (
          <option value="" disabled>
            {unsetLabel(rule)}
          </option>
        )}
        {(rule.options ?? []).map((o) => (
          <option key={String(o.value)} value={o.value ?? ""}>
            {o.label}
          </option>
        ))}
      </select>
    );
  }
  if (rule.type === "multi") {
    const list = Array.isArray(value) ? (value as string[]) : [];
    return (
      <span style={{ display: "inline-flex", flexWrap: "wrap", gap: space.sm }}>
        {(rule.options ?? []).map((o) => {
          const v = String(o.value);
          return (
            <label key={v}>
              <input
                type="checkbox"
                checked={list.includes(v)}
                onChange={(e) => onChange(e.target.checked ? [...list, v] : list.filter((x) => x !== v))}
              />
              {o.label}
            </label>
          );
        })}
      </span>
    );
  }
  if (rule.type === "order") {
    // 세로 목록 + 손잡이로 끌어 순서 바꾸기(12/08). 자료 이름·목록은 catalog options 그대로, 값은 판단에 그대로 가는 순서 목록.
    return (
      <SourceOrderList
        label={rule.label}
        options={rule.options ?? []}
        value={Array.isArray(value) ? (value as string[]).filter((x): x is string => typeof x === "string") : []}
        defaultOrder={Array.isArray(shipperDefault) ? (shipperDefault as unknown[]).filter((x): x is string => typeof x === "string") : null}
        onChange={onChange}
      />
    );
  }
  // select_list: 정렬 기준(앞이 우선). 비우면 서류 순서 (로직 점검 반영 11/25)
  const list = Array.isArray(value) ? (value as string[]) : [];
  const label = (v: string) => rule.options?.find((o) => o.value === v)?.label ?? v;
  const rest = (rule.options ?? []).filter((o) => !list.includes(String(o.value)));
  return (
    <span style={{ display: "inline-flex", gap: space.xs, flexWrap: "wrap", alignItems: "center" }}>
      {list.length === 0 && <span style={{ color: colors.muted }}>{pending ? SETTINGS.pending.empty : SETTINGS.docOrder}</span>}
      {list.map((v, i) => (
        <span key={v} style={{ border: `1px solid ${colors.border}`, borderRadius: 4, padding: "0 4px" }}>
          {i + 1}. {label(v)}{" "}
          <button
            type="button"
            className="mini"
            onClick={() => onChange(list.filter((x) => x !== v))}
            aria-label={`${label(v)} ${SETTINGS.removeSort}`}
          >
            ✕
          </button>
        </span>
      ))}
      {rest.length > 0 && (
        <select
          value=""
          onChange={(e) => e.target.value && onChange([...list, e.target.value])}
          aria-label={rule.label}
        >
          <option value="">{SETTINGS.addSort}</option>
          {rest.map((o) => (
            <option key={String(o.value)} value={String(o.value)}>
              {o.label}
            </option>
          ))}
        </select>
      )}
    </span>
  );
}

export function RuleGroups({
  catalog,
  values,
  defaults,
  shipperDefaults,
  onChange,
  unsaved = false,
  savedCount = 0,
  pendingKeys = [],
  aiSuggested = {},
  commonSuggested = {},
}: {
  catalog: Catalog;
  values: ShipperValues;
  defaults: ShipperValues;
  /** 선택 화주의 저장소 기본(default.json + 저장소 화주 파일, 화면 저장 값 제외). 없으면 기본 순서 복원 버튼을 끈다 */
  shipperDefaults?: ShipperValues | null;
  onChange: (key: string, value: RuleValue, exception?: ShipperException) => void;
  /** 저장하지 않은 변경이 있는지([검색 확인]은 저장 뒤에만) */
  unsaved?: boolean;
  /** 저장이 성공할 때마다 늘어나는 수(메모 칸을 보기 상태로 되돌림) */
  savedCount?: number;
  /** 아직 고르지 않은 규칙 키(새 화주 12/08) */
  pendingKeys?: string[];
  /** AI가 첫 선적서류로 미리 채운 규칙(키 → 근거). 사람이 바꾸면 부르는 쪽이 뺀다(초록 → 파랑, 12/12) */
  aiSuggested?: Record<string, string>;
  /** 공통 값으로 미리 채운 규칙(키 → 이유, 회색). 사람이 바꾸면 빠진다 */
  commonSuggested?: Record<string, string>;
}) {
  const commonOf = (keys: string[]) => keys.map((k) => commonSuggested[k]).filter(Boolean).join(" / ") || undefined;
  const aiOf = (keys: string[]) => keys.map((k) => aiSuggested[k]).filter(Boolean).join(" / ") || undefined;
  const pendingSet = new Set(pendingKeys);
  const exceptions = (Array.isArray(values.exceptions) ? values.exceptions : []) as ShipperException[];
  const combos = combosFor(catalog, values);
  const comboKeys = new Set(combos.flatMap((c) => c.keys));
  const allRules = catalog.groups.flatMap((g) => g.rules);
  // 색상 비교(color_check)는 맨 위 '화주 특이사항'에만 그린다(규칙 영역·묶음에서 중복으로 보이지 않게, 12/08)
  const colorRule = colorOnTop(values) ? allRules.find((r) => r.key === "color_check") : undefined;

  // 신고 묶음 중요 조건(모선·제조업소·재질·색상)을 끌 때는 먼저 묻는다(12/07). [해제]해도 편집 상태만 바뀌고
  // 실제 저장은 기존 [저장] → 저장 확인 팝업으로 한다. 취소·X·Esc면 체크를 그대로 둔다.
  const [askOff, setAskOff] = useState<RuleDef | null>(null);

  const change = (rule: RuleDef, v: RuleValue) => {
    if (rule.type === "bool" && v === false && values[rule.key] !== false && SETTINGS.confirmOff.impact[rule.key]) {
      setAskOff(rule);
      return;
    }
    apply(rule, v);
  };

  const apply = (rule: RuleDef, v: RuleValue) => {
    const differs = JSON.stringify(v) !== JSON.stringify(defaults[rule.key]);
    if (rule.exception && differs && !exceptions.some((e) => e.key === rule.key)) {
      const reason = window.prompt(SETTINGS.reasonPrompt(rule.label), SETTINGS.reasonDefault);
      if (!reason) return; // 이유 없이는 예외를 켜지 않는다(RULES 11-12)
      onChange(rule.key, v, { key: rule.key, reason, basis: "확인 필요", since: new Date().toISOString().slice(0, 10) });
      return;
    }
    onChange(rule.key, v);
  };

  // 묶음마다 흰 카드, 규칙 사이 얇은 구분선 (UI 개편 11/26, 프로토타입 화면 구조)
  return (
    <div>
      {/* 화주 메모·특이사항(서술형 참고 메모)은 맨 위. 화주마다 따로 저장되고 규칙 영역 순서·동작은 그대로(12/07).
          key = 화주·저장 횟수: 화주를 바꾸거나 저장에 성공하면 보기 상태로 새로 그린다 */}
      <ShipperNotes
        key={`${String(values.shipper_id ?? "")}|${savedCount}`}
        value={typeof values.shipper_notes === "string" ? values.shipper_notes : ""}
        onChange={(text) => onChange("shipper_notes", text)}
        card={Boolean(colorRule)}
      >
        {colorRule && (
          // ② 색상 비교: 기존 color_check를 뒤집어 보인다(체크 = 비교 안 함 = false). 새 키 없음, 규칙이라 기존 저장·버전 흐름(12/08)
          <div style={{ marginTop: space.md, paddingTop: space.sm + 4, borderTop: `1px solid ${colors.line}` }}>
            <h4 style={{ margin: 0, paddingBottom: space.sm, fontSize: font.md, fontWeight: 700, color: colors.text }}>
              {SETTINGS.colorSkip.title}
            </h4>
            <div style={{ display: "flex", alignItems: "center", gap: space.sm, flexWrap: "wrap" }}>
              <input
                type="checkbox"
                id="color-skip"
                checked={values.color_check === false}
                onChange={(e) => change(colorRule, !e.target.checked)}
              />
              <label htmlFor="color-skip">{SETTINGS.colorSkip.label}</label>
              {JSON.stringify(values.color_check) !== JSON.stringify(defaults.color_check) && (
                <Badge tone="info">{SETTINGS.differs}</Badge>
              )}
            </div>
            <Note indent>{SETTINGS.colorSkip.description}</Note>
            <Note indent>{SETTINGS.colorSkip.separate}</Note>
          </div>
        )}
      </ShipperNotes>
      {askOff && (
        <Modal
          title={SETTINGS.confirmOff.title}
          onClose={() => setAskOff(null)}
          width={460}
          footer={
            <>
              <Button onClick={() => setAskOff(null)}>{SETTINGS.confirmOff.cancel}</Button>
              <Button
                variant="danger"
                onClick={() => {
                  const r = askOff;
                  setAskOff(null);
                  apply(r, false);
                }}
              >
                {SETTINGS.confirmOff.ok}
              </Button>
            </>
          }
        >
          <p style={{ marginTop: 0 }}>
            <span style={{ color: colors.muted }}>{SETTINGS.confirmOff.item}</span> <strong>{askOff.label}</strong>
          </p>
          <p style={{ margin: 0 }}>{SETTINGS.confirmOff.impact[askOff.key]}</p>
          <p style={{ margin: `${space.sm}px 0 0`, fontSize: font.sm, color: colors.muted }}>{SETTINGS.confirmOff.note}</p>
        </Modal>
      )}
      {catalog.groups.map((g) => (
        <section
          key={g.id}
          aria-label={g.label}
          style={{
            background: colors.bg,
            border: `1px solid ${colors.border}`,
            borderRadius: radius,
            padding: `${space.md}px ${space.md + 2}px ${space.xs}px`,
            marginBottom: space.md,
          }}
        >
          <h3 style={{ margin: 0, paddingBottom: space.sm + 4, fontSize: font.lg, fontWeight: 700, color: colors.text }}>
            {g.label}
          </h3>

          {g.id === "intake" && (
            // 드라이브 접수 폴더: 화주를 고르면 자기 가명 폴더를 자동 연결·표시(12/02). 저장 값이 아니라 규칙 [저장]과 무관
            // key = 화주: 화주를 바꾸면 새로 그려 그 화주의 폴더를 다시 불러온다
            <Row>
              <DriveFolderAuto key={String(values.shipper_id ?? "")} shipperId={String(values.shipper_id ?? "")} />
            </Row>
          )}

          {combos
            .filter((c) => c.group === g.id)
            .map((c) => (
              // 묶음(combos)은 그 묶음이 놓일 영역 맨 위에 한 줄(DESIGN 7장: 접수 영역 드라이브 접수 폴더 다음, 받는 서류 앞)
              <ComboRow
                key={c.id}
                combo={c}
                rules={allRules}
                values={values}
                defaults={defaults}
                onPick={(rule, v) => change(rule, v)}
                pending={c.keys.some((k) => pendingSet.has(k))}
                ai={aiOf(c.keys)}
                common={commonOf(c.keys)}
              />
            ))}

          {g.rules.map((r) => {
            // 묶음에 든 규칙은 원래 자리에 그리지 않는다(같은 값을 두 곳에서 바꾸지 않게)
            if (comboKeys.has(r.key) || (colorRule && r.key === "color_check")) return null;
            // 현품 사진 설정 3개 키는 한 영역(PhotoSettings)으로 묶어 '받는 서류' 바로 아래에 그린다
            if (r.key === "photo_color_required" || r.key === "photo_color_products") return null;
            if (r.key === "photo_submission_mode") {
              return (
                <Row
                  key={r.key}
                  ai={aiOf(["photo_submission_mode", "photo_color_required", "photo_color_products"])}
                  common={commonOf(["photo_submission_mode", "photo_color_required", "photo_color_products"])}
                >
                  <PhotoSettings
                    modeRule={r}
                    colorRule={g.rules.find((x) => x.key === "photo_color_required")}
                    productsRule={g.rules.find((x) => x.key === "photo_color_products")}
                    values={values}
                    onChange={(key, value) => onChange(key, value)}
                    pendingKeys={pendingKeys}
                  />
                </Row>
              );
            }
            const v = values[r.key];
            const pending = pendingSet.has(r.key);
            const unset = !pending && isUnset(r, v);
            const empty = pending ? emptyChoice(r) : null;
            // 공통 기본값이 없는 칸(allow_unset, 기본 null)은 고른 값을 '공통과 다름'으로 보이지 않는다
            const noDefault = (r as UnsetRule).allow_unset && (defaults[r.key] ?? null) === null;
            const differs = !pending && !r.fixed && !noDefault && JSON.stringify(v) !== JSON.stringify(defaults[r.key]);
            const ex = exceptions.find((e) => e.key === r.key);
            const isBool = r.type === "bool";
            const below = r.type === "multi" || r.type === "order" || r.type === "spec_overrides"; // 이름 아래 줄에 입력
            const input =
              r.type === "spec_overrides" ? (
                // 실적별 재질 구분 고정 표(12/07). 선택지는 판단 담당 API, 화주 설정 spec_option_exclude는 선택지에서만 뺀다
                <SpecOverridesTable
                  shipperId={String(values.shipper_id ?? "")}
                  value={(Array.isArray(v) ? v : []) as SpecOverride[]}
                  exclude={(Array.isArray(values.spec_option_exclude) ? values.spec_option_exclude : []) as string[]}
                  maxRows={r.max_rows}
                  label={r.label}
                  onChange={(rows) => change(r, rows)}
                />
              ) : (
                <RuleInput
                  rule={r}
                  value={v ?? null}
                  onChange={(nv) => change(r, nv)}
                  shipperDefault={shipperDefaults?.[r.key]}
                  pending={pending}
                />
              );
            return (
              <Row key={r.key} ai={aiOf([r.key])} common={commonOf([r.key])}>
                <div style={{ display: "flex", alignItems: "center", gap: space.sm, flexWrap: "wrap" }}>
                  {isBool && input}
                  <span>{r.label}</span>
                  {!isBool && !below && input}
                  {pending && <Badge tone="needCheck">{SETTINGS.pending.badge}</Badge>}
                  {empty && (
                    <Button small onClick={() => change(r, empty.value)}>
                      {empty.label}
                    </Button>
                  )}
                  {unset && <Badge tone="needCheck">{unsetLabel(r)}</Badge>}
                  {r.fixed && <Badge>{SETTINGS.fixed}</Badge>}
                  {r.proposal && <span style={{ fontSize: font.sm, color: colors.muted }}>{SETTINGS.proposal}</span>}
                  {r.advanced && <Badge>{SETTINGS.advanced}</Badge>}
                  {differs && !r.exception && <Badge tone="info">{SETTINGS.differs}</Badge>}
                  {r.exception && (differs || ex) && (
                    <Badge tone="edited" title={ex ? `${ex.reason} (${ex.since ?? ""})` : ""}>
                      {SETTINGS.exception}
                    </Badge>
                  )}
                </div>
                {below && <div style={{ marginTop: space.sm }}>{input}</div>}
                <Note indent={isBool}>{r.description}</Note>
                {unset && <Note indent={isBool}>{SETTINGS.unsetHint}</Note>}
                {SETTINGS.notLinked[r.key] && (
                  <Note indent={isBool}>
                    {SETTINGS.notLinkedLabel} {SETTINGS.notLinked[r.key]}
                  </Note>
                )}
                {SETTINGS.effects[r.key] && (
                  <Note indent={isBool} tone="effect">
                    {SETTINGS.effectLabel} {SETTINGS.effects[r.key]}
                  </Note>
                )}
                {r.key === "folder_search_basis" && (
                  // [검색 확인]: 저장된 기준으로 실제 드라이브 검색(12/07). key = 화주·고른 값 → 바뀌면 이전 알림 초기화.
                  // 같은 줄의 ReferenceUpload와 key가 같으면 key가 바뀔 때 이전 버튼이 남아 두 개로 보인다(12/10) → 앞말로 구분
                  <FolderSearchCheck
                    key={`check|${String(values.shipper_id ?? "")}|${String(v ?? "")}`}
                    shipperId={String(values.shipper_id ?? "")}
                    unsaved={unsaved}
                  />
                )}
                {r.key === "folder_search_basis" && (
                  <ReferenceUpload
                    key={`upload|${String(values.shipper_id ?? "")}|${String(v ?? "")}`}
                    shipperId={String(values.shipper_id ?? "")}
                    basis={String(v ?? "")}
                    unsaved={unsaved}
                  />
                )}
              </Row>
            );
          })}
        </section>
      ))}
    </div>
  );
}

/** 규칙 한 줄: 위쪽 얇은 구분선 + 여백. ai = AI 추천 근거(새 화주 12/12) → 초록 바탕·'AI 추천' 글자·근거 한 줄 */
function Row({ children, ai, common }: { children: ReactNode; ai?: string; common?: string }) {
  if (!ai && common)
    return (
      <div
        data-common-default="true"
        style={{
          padding: `${space.sm + 4}px ${space.sm}px`,
          borderTop: `1px solid ${colors.line}`,
          borderLeft: `3px solid ${colors.approved}`,
          background: colors.bgSubtle,
          accentColor: colors.muted, // 공통 값은 회색(직접 고른 값 파랑·AI 추천 초록과 구분)
        }}
      >
        {children}
        <div style={{ display: "flex", gap: space.xs, alignItems: "center", flexWrap: "wrap", marginTop: space.xs, fontSize: font.sm, color: colors.muted }}>
          <Badge>{SETTINGS.first.commonBadge}</Badge>
          <span>{common}</span>
        </div>
      </div>
    );
  if (!ai) return <div style={{ padding: `${space.sm + 4}px 0`, borderTop: `1px solid ${colors.line}` }}>{children}</div>;
  return (
    <div
      data-ai-suggested="true"
      style={{
        padding: `${space.sm + 4}px ${space.sm}px`,
        borderTop: `1px solid ${colors.line}`,
        borderLeft: `3px solid ${colors.ok}`,
        background: colors.okSoft,
        accentColor: colors.ok, // 체크박스·라디오도 초록(직접 고른 값은 기본 파랑)
      }}
    >
      {children}
      <div style={{ display: "flex", gap: space.xs, alignItems: "center", flexWrap: "wrap", marginTop: space.xs, fontSize: font.sm, color: colors.ok }}>
        <Badge tone="ok">{SETTINGS.first.aiBadge}</Badge>
        <span>
          {SETTINGS.first.aiEvidence} {ai}
        </span>
      </div>
    </div>
  );
}

/** 설명 한 줄(체크박스 규칙은 체크박스만큼 들여씀) */
function Note({
  children,
  indent = false,
  tone = "muted",
  id,
}: {
  children: ReactNode;
  indent?: boolean;
  tone?: "muted" | "effect";
  id?: string;
}) {
  return (
    <div
      id={id}
      style={{
        fontSize: font.sm,
        color: tone === "effect" ? colors.brand : colors.muted,
        marginTop: space.xs,
        marginLeft: indent ? 22 : 0,
      }}
    >
      {children}
    </div>
  );
}
