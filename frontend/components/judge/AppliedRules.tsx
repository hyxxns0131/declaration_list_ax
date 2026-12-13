"use client";
// 현재 적용 중인 규칙(읽기 전용, 시연 피드백 ③). 체크박스를 두지 않는다 — 바꾸기는 탭 1 기업 설정(은진 파트).
// 은진 파트 코드는 고치지 않고 조회 API(lib/api/settings: getRules·getShipper)만 부른다. 규칙 이름·설명도 거기서 읽는다.
// 12/01: 접힌 상태에도 요약 두 줄(이 화주만 다른 규칙 + 재질 근거 순서), 펼치면 '없음' 규칙은 빼고 보여 줌. 파랑 = 이 화주만 다름.
// props: shipperId. 담당: LSY
import Link from "next/link";
import { useEffect, useState } from "react";

import { Button } from "@/components/ui/Button";
import { Card } from "@/components/ui/Card";
import { ErrorLine, Skeleton } from "@/components/ui/StateBox";
import { colors, font, space } from "@/components/ui/tokens";
import { getRules, getShipper } from "@/lib/api/settings";
import { JUDGE } from "@/lib/text/judge";
import type {
  Catalog,
  RuleDef,
  RuleValue,
  ShipperValues,
} from "@/lib/types/settings";

const R = JUDGE.rules;

function show(rule: RuleDef, value: RuleValue | undefined): string {
  if (value === undefined || value === null || value === "") return R.none;
  if (typeof value === "boolean") return value ? R.on : R.off;
  const label = (v: string | null) =>
    rule.options?.find((o) => o.value === v)?.label ?? String(v);
  if (Array.isArray(value)) {
    if (!value.length) return R.none;
    const parts = value.map((v) =>
      typeof v === "string"
        ? label(v)
        : "record_no" in v
          ? `${v.record_no}${v.model ? `(${v.model})` : ""} → ${v.spec}`
          : v.key,
    );
    return rule.type === "order" ? parts.join(" → ") : parts.join(", ");
  }
  return typeof value === "string" ? label(value) : String(value);
}

export function AppliedRules({ shipperId }: { shipperId: string }) {
  const [catalog, setCatalog] = useState<Catalog | null>(null);
  const [values, setValues] = useState<ShipperValues | null>(null);
  const [changed, setChanged] = useState<string[]>([]);
  const [open, setOpen] = useState(false);
  const [error, setError] = useState<unknown>(null);

  useEffect(() => {
    if (!shipperId) return;
    setValues(null);
    setError(null);
    Promise.all([getRules(), getShipper(shipperId)])
      .then(([rules, shipper]) => {
        setCatalog(rules.catalog);
        setValues(shipper.settings);
        setChanged(shipper.differs_from_default);
      })
      .catch(setError);
  }, [shipperId]);

  const groups = (catalog?.groups ?? []).filter((g) =>
    (R.groups as readonly string[]).includes(g.id),
  );
  const allRules = groups.flatMap((g) => g.rules);
  const orderRule = allRules.find((r) => r.type === "order");
  const diffRules = allRules.filter(
    (r) => changed.includes(r.key) && r !== orderRule,
  );
  // 펼친 표에서는 값이 '없음'인 규칙(안 쓰는 규칙)은 뺀다
  const used = (rule: RuleDef) =>
    values !== null && show(rule, values[rule.key]) !== R.none;

  return (
    <Card
      title={R.title}
      actions={
        <span
          style={{
            display: "inline-flex",
            gap: space.sm,
            alignItems: "center",
          }}
        >
          <Link
            href="/settings/rules/"
            style={{ fontSize: font.sm, color: colors.primary }}
          >
            {R.edit}
          </Link>
          <Button small variant="ghost" onClick={() => setOpen(!open)}>
            {open ? R.hide : R.show}
          </Button>
        </span>
      }
    >
      {error !== null && <ErrorLine error={error} />}
      {values === null && error === null && <Skeleton lines={1} />}
      {values && (
        <div style={{ display: "grid", gap: 6, fontSize: font.sm }}>
          {/* 규칙마다 작은 칩: 이름(보통 글씨) + 값(켬/끔 작은 표). 한 줄에 다 붙이면 읽기 어려워서(12/01) */}
          <div
            style={{
              display: "flex",
              flexWrap: "wrap",
              alignItems: "center",
              gap: 6,
            }}
          >
            <span style={{ color: colors.muted }}>{R.differs}</span>
            {diffRules.length ? (
              diffRules.map((r) => (
                <span
                  key={r.key}
                  title={r.description}
                  style={{
                    display: "inline-flex",
                    alignItems: "center",
                    gap: 6,
                    border: `1px solid ${colors.border}`,
                    borderRadius: 999,
                    padding: "1px 4px 1px 10px",
                    background: colors.bg,
                  }}
                >
                  {r.label}
                  <span
                    style={{
                      fontSize: font.sm - 1,
                      fontWeight: 700,
                      borderRadius: 999,
                      padding: "0 7px",
                      color: colors.primary,
                      background: colors.primarySoft,
                    }}
                  >
                    {show(r, values[r.key])}
                  </span>
                </span>
              ))
            ) : (
              <span style={{ color: colors.muted }}>{R.noDiff}</span>
            )}
          </div>
          {orderRule && (
            <div>
              <span style={{ color: colors.muted }}>{orderRule.label} </span>
              {show(orderRule, values[orderRule.key])}
            </div>
          )}
        </div>
      )}
      {open && values && (
        <div
          style={{
            display: "grid",
            gridTemplateColumns: "repeat(auto-fit, minmax(260px, 1fr))",
            gap: space.md,
            marginTop: space.sm,
          }}
        >
          <p
            style={{
              gridColumn: "1 / -1",
              margin: 0,
              color: colors.muted,
              fontSize: font.sm,
            }}
          >
            {R.legend}
          </p>
          {groups.map((g) => (
            <div key={g.id}>
              <div
                style={{
                  fontWeight: 700,
                  fontSize: font.sm,
                  marginBottom: space.xs,
                }}
              >
                {g.label}
              </div>
              <div>
                {g.rules.filter(used).map((rule) => (
                  <div
                    key={rule.key}
                    title={rule.description}
                    style={{
                      display: "flex",
                      flexDirection: rule.type === "order" ? "column" : "row", // 순서 규칙은 이름 아래에 한 줄로(12/01, 잘림 방지)
                      justifyContent: "space-between",
                      gap: rule.type === "order" ? 2 : space.sm,
                      padding: "2px 0",
                      borderTop: `1px solid ${colors.border}`,
                      fontSize: font.sm,
                    }}
                  >
                    <span
                      style={{
                        color: colors.text,
                        flex: "1 1 auto",
                        minWidth: 0,
                      }}
                    >
                      {rule.label}
                    </span>
                    <span
                      style={{
                        flex: "0 1 auto",
                        maxWidth: rule.type === "order" ? "100%" : "55%",
                        textAlign: rule.type === "order" ? "left" : "right",
                        fontWeight: changed.includes(rule.key) ? 700 : 400,
                        color: changed.includes(rule.key)
                          ? colors.primary
                          : colors.muted,
                      }}
                    >
                      {rule.type === "order"
                        ? show(rule, values[rule.key])
                            .split(" → ")
                            .map((s, i) => (
                              <span key={s} style={{ whiteSpace: "nowrap" }}>
                                {i > 0 && " → "}
                                {s}
                              </span>
                            ))
                        : show(rule, values[rule.key])}
                    </span>
                  </div>
                ))}
              </div>
            </div>
          ))}
        </div>
      )}
    </Card>
  );
}
