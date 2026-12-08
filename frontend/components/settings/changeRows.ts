// 저장 확인 팝업의 '변경 항목 / 이전 / 변경 후' 줄 만들기(회의 결정 12/05). 담당: JUJ
// 코드 키 대신 catalog의 설정 이름·선택지 문구를 쓴다. 표시 묶음(combos, 예: 실적 구분 기준)은 묶음 이름 한 줄로 보인다.
// 값을 바꾸지 않는 순수 함수 — 저장은 팝업에서 [확인하고 적용]을 눌렀을 때만 한다.
import { colorOnTop, comboIndex, combosFor } from "@/components/settings/RuleGroups";
import { SETTINGS } from "@/lib/text/settings";
import type { Catalog, RuleDef, RuleValue, ShipperException, ShipperValues, SpecOverride } from "@/lib/types/settings";

const C = SETTINGS.confirm;

export interface ChangeRow {
  key: string;
  label: string;
  before: string;
  after: string;
}

const same = (a: RuleValue | undefined, b: RuleValue | undefined) =>
  JSON.stringify(a ?? null) === JSON.stringify(b ?? null);

function optionLabel(rule: RuleDef, v: unknown): string {
  const hit = (rule.options ?? []).find((o) => o.value === v);
  return hit ? hit.label : String(v);
}

/** 설정 값 하나를 화면 문구로(켬/끔, 선택지 이름, 목록, 비어 있음) */
export function showValue(rule: RuleDef, v: RuleValue | undefined): string {
  const unset = (rule as RuleDef & { unset_label?: string }).unset_label;
  switch (rule.type) {
    case "bool":
      return v ? C.on : C.off;
    case "int":
      return typeof v === "number" ? String(v) : C.noLimit;
    case "text": {
      const t = typeof v === "string" ? v.trim().replace(/\s*\n\s*/g, " / ") : "";
      if (!t) return C.empty;
      return t.length > 60 ? `${t.slice(0, 60)}…` : t;
    }
    case "select":
      if (v === null || v === undefined) {
        const nullOpt = (rule.options ?? []).find((o) => o.value === null);
        return nullOpt?.label ?? unset ?? C.none;
      }
      return optionLabel(rule, v);
    case "multi": {
      const list = Array.isArray(v) ? v : [];
      return list.length ? list.map((x) => optionLabel(rule, x)).join(", ") : C.none;
    }
    case "order": {
      const list = Array.isArray(v) ? v : [];
      return list.length ? list.map((x) => optionLabel(rule, x)).join(" → ") : C.none;
    }
    case "spec_overrides":
      return SETTINGS.specOverrides.summary((Array.isArray(v) ? v : []) as SpecOverride[]);
    case "select_list": {
      const list = Array.isArray(v) ? v : [];
      return list.length ? list.map((x) => optionLabel(rule, x)).join(" → ") : C.docOrder;
    }
    default:
      return v === null || v === undefined ? C.none : String(v);
  }
}

function showExceptions(v: RuleValue | undefined, rules: RuleDef[]): string {
  const list = (Array.isArray(v) ? v : []) as ShipperException[];
  if (!list.length) return C.none;
  return list
    .map((e) => `${rules.find((r) => r.key === e.key)?.label ?? e.key}: ${e.reason}`)
    .join(" / ");
}

/** 저장된 값(before)과 지금 입력(after)의 차이. 바뀐 것이 없으면 빈 목록 */
export function changeRows(
  catalog: Catalog,
  before: ShipperValues,
  after: ShipperValues,
  beforeUnset: string[] = [],
  afterUnset: string[] = [],
): ChangeRow[] {
  const rules = catalog.groups.flatMap((g) => g.rules);
  // 미설정(12/08): 값이 같아도(null) '미설정 → 직접 고른 값'이면 바뀐 것으로, 미설정은 '미설정'으로 보인다
  const pb = new Set(beforeUnset);
  const pa = new Set(afterUnset);
  const sameState = (k: string) => pb.has(k) === pa.has(k);
  const combos = combosFor(catalog, after); // A사(color_skip_on_top)는 색상 없는 묶음
  const done = new Set<string>();
  const out: ChangeRow[] = [];

  for (const g of catalog.groups) {
    for (const c of combos.filter((x) => x.group === g.id)) {
      c.keys.forEach((k) => done.add(k));
      if (c.keys.every((k) => same(before[k], after[k]) && sameState(k))) continue;
      const label = (vals: ShipperValues, pending: Set<string> = new Set()) => {
        if (c.keys.some((k) => pending.has(k))) return SETTINGS.pending.value;
        const i = comboIndex(c, vals);
        if (i >= 0) return c.options[i].label;
        // 선택지와 맞지 않는 값이면 규칙별로 풀어서
        return c.keys
          .map((k) => {
            const r = rules.find((x) => x.key === k);
            return `${c.parts?.[k] ?? r?.label ?? k} ${r ? showValue(r, vals[k]) : String(vals[k])}`;
          })
          .join(", ");
      };
      out.push({ key: c.id, label: c.label, before: label(before, pb), after: label(after, pa) });
    }
    for (const r of g.rules) {
      if (done.has(r.key) || r.fixed || (same(before[r.key], after[r.key]) && sameState(r.key))) continue;
      if (r.key === "color_check" && colorOnTop(after)) {
        // 화면 맨 위 '시험성적서 색상 비교를 하지 않음' 체크박스와 같은 말로(체크 = color_check 끔, 12/08)
        const show = (v: RuleValue | undefined) => (v === false ? SETTINGS.colorSkip.checked : SETTINGS.colorSkip.unchecked);
        out.push({ key: r.key, label: SETTINGS.colorSkip.label, before: show(before[r.key]), after: show(after[r.key]) });
        continue;
      }
      out.push({
        key: r.key,
        label: r.label,
        before: pb.has(r.key) ? SETTINGS.pending.value : showValue(r, before[r.key]),
        after: pa.has(r.key) ? SETTINGS.pending.value : showValue(r, after[r.key]),
      });
    }
  }
  if ((before.shipper_notes ?? "") !== (after.shipper_notes ?? "")) {
    // 화주별 특이사항(메모): 규칙이 아니라 버전 기록에는 들어가지 않지만 무엇을 저장하는지 팝업에 보인다
    out.push({
      key: "shipper_notes",
      label: colorOnTop(after) ? `${SETTINGS.notes.cardTitle} ${SETTINGS.notes.memoTitle}` : SETTINGS.notes.title,
      before: SETTINGS.notes.summary(before.shipper_notes),
      after: SETTINGS.notes.summary(after.shipper_notes),
    });
  }
  if (!same(before.exceptions, after.exceptions)) {
    out.push({
      key: "exceptions",
      label: C.exceptions,
      before: showExceptions(before.exceptions, rules),
      after: showExceptions(after.exceptions, rules),
    });
  }
  return out;
}
