"use client";
// 받는 서류 › 현품사진 아래 사진 설정: 받는 방식(재사용/건마다), 색상 확인 사진 필수 제품. 화주별 저장(규칙 [저장]). 담당: JUJ
// 실제 사진 업로드·품목 연결은 하지 않는다(서류 접수 단계). 규칙 이름·설명은 catalog, 화면 문구는 lib/text/settings.ts
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { colors, font, radius, space } from "@/components/ui/tokens";
import { SETTINGS } from "@/lib/text/settings";
import type { RuleDef, RuleValue, ShipperValues } from "@/lib/types/settings";

const P = SETTINGS.photo;

export function PhotoSettings({
  modeRule,
  colorRule,
  productsRule,
  values,
  onChange,
  pendingKeys = [],
}: {
  modeRule: RuleDef;
  colorRule?: RuleDef;
  productsRule?: RuleDef;
  values: ShipperValues;
  onChange: (key: string, value: RuleValue) => void;
  /** 아직 고르지 않은 규칙 키(새 화주 12/08) */
  pendingKeys?: string[];
}) {
  const pending = (key?: string) => Boolean(key && pendingKeys.includes(key));
  // 색상 사진 필수를 '사용 안 함'으로 정하면 대상 제품 칸은 쓰지 않으므로 빈칸으로 함께 정한다(미설정으로 남아 막히지 않게)
  const setColor = (v: boolean) => {
    if (!colorRule) return;
    onChange(colorRule.key, v);
    if (!v && productsRule && pending(productsRule.key)) onChange(productsRule.key, "");
  };
  const photoRequired = Array.isArray(values.required_docs) && values.required_docs.some((d) => d === "PHOTO");
  const colorOn = colorRule ? Boolean(values[colorRule.key]) : false;
  const products = productsRule && typeof values[productsRule.key] === "string" ? String(values[productsRule.key]) : "";
  return (
    <fieldset style={{ margin: 0, padding: space.md, border: `1px solid ${colors.border}`, borderRadius: radius }}>
      <legend style={{ padding: `0 ${space.xs}px`, fontWeight: 700 }}>{P.title}</legend>
      <p style={{ marginTop: 0, color: colors.muted, fontSize: font.sm }}>
        {P.intro} {pending(modeRule.key) && <Badge tone="needCheck">{SETTINGS.pending.badge}</Badge>}
      </p>

      <div role="radiogroup" aria-label={modeRule.label} style={{ display: "flex", flexWrap: "wrap", gap: space.sm }}>
        {(modeRule.options ?? []).map((o) => {
          const value = String(o.value);
          const selected = values[modeRule.key] === value;
          return (
            <label
              key={value}
              style={{
                flex: "1 1 220px",
                padding: space.md,
                cursor: "pointer",
                border: `1px solid ${selected ? colors.primary : colors.border}`,
                borderRadius: radius,
                background: selected ? colors.primarySoft : colors.bg,
              }}
            >
              <span style={{ display: "flex", gap: space.sm, alignItems: "center", fontWeight: 600 }}>
                <input
                  type="radio"
                  name={`photo-mode-${String(values.shipper_id ?? "")}`}
                  value={value}
                  checked={selected}
                  onChange={() => onChange(modeRule.key, value)}
                />
                {o.label}
              </span>
              <span style={{ display: "block", marginTop: space.xs, color: colors.muted, fontSize: font.sm }}>
                {P.modeHelp[value] ?? modeRule.description}
              </span>
            </label>
          );
        })}
      </div>

      {colorRule && (
        <div style={{ marginTop: space.md }}>
          <label style={{ display: "flex", alignItems: "center", gap: space.sm }}>
            <input type="checkbox" checked={colorOn} onChange={(e) => setColor(e.target.checked)} />
            {colorRule.label}
            {pending(colorRule.key) && <Badge tone="needCheck">{SETTINGS.pending.badge}</Badge>}
          </label>
          {pending(colorRule.key) && (
            <Button small onClick={() => setColor(false)} style={{ marginTop: space.xs }}>
              {SETTINGS.pending.off}
            </Button>
          )}
          <p style={{ color: colors.muted, fontSize: font.sm, marginBottom: 0 }}>{colorRule.description}</p>
          {colorOn && productsRule && (
            <div style={{ marginTop: space.sm }}>
              <label style={{ display: "block", fontWeight: 600 }}>
                {productsRule.label}
                <textarea
                  value={products}
                  onChange={(e) => onChange(productsRule.key, e.target.value)}
                  rows={3}
                  maxLength={productsRule.max_length}
                  placeholder={P.productsPlaceholder}
                  style={{
                    display: "block",
                    width: "100%",
                    boxSizing: "border-box",
                    marginTop: space.xs,
                    padding: space.sm,
                    border: `1px solid ${colors.border}`,
                    borderRadius: radius,
                    font: "inherit",
                  }}
                />
              </label>
              <p style={{ fontSize: font.sm, color: colors.muted }}>{productsRule.description}</p>
              {products.trim() ? (
                <p style={{ fontSize: font.sm, color: colors.primary }}>{P.productsSet}</p>
              ) : (
                <p role="status" style={{ fontSize: font.sm, color: colors.muted }}>
                  {P.productsNeeded}
                </p>
              )}
            </div>
          )}
        </div>
      )}

      <p style={{ marginBottom: 0, color: colors.muted, fontSize: font.sm }}>
        {photoRequired ? P.photoIncluded : P.photoMissing} {P.saveHint}
      </p>
    </fieldset>
  );
}
