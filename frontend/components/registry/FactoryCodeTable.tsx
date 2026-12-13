"use client";
// 해외제조업소 코드 표 (DESIGN 6장, A2-5): 코드·업소명·만료일·상태. 담당: LSY(12/04부터)
// 12/07(HS 요청): 표는 코드·상태만, [자세히 보기]를 누르면 업소명·만료일(입력·찾기)·출처를 팝업으로 띄운다. 위에 숫자 한 줄(전체·유효·만료).
// 12/04: 등록일은 안 씀 — 만료일만(사이트 값). 못 찾으면 만료일 직접 입력 또는 업소명으로 사이트 찾기 → 고르기.
import { Fragment, useCallback, useEffect, useState } from "react";
import { createPortal } from "react-dom";

import { Badge, type Tone } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { Modal } from "@/components/ui/Modal";
import { ErrorLine, Notice, Skeleton } from "@/components/ui/StateBox";
import { colors, font, space } from "@/components/ui/tokens";
import { fmtDate } from "@/lib/format";
import { getFactories, getMissingFactories, type MissingFactory, patchFactoryExpires, searchFactorySite, type SiteFactory } from "@/lib/api/registry";
import { REGISTRY } from "@/lib/text/registry";
import type { FactoryCode, FactoryStatus } from "@/lib/types/registry";

const F = REGISTRY.factories;
const TONE: Record<FactoryStatus, Tone> = { 유효: "ok", "만료 임박": "edited", 만료: "mismatch", "확인 필요": "needCheck" };

const th = { textAlign: "left", padding: space.xs, borderBottom: `1px solid ${colors.border}`, fontSize: font.sm } as const;
const td = { padding: space.xs, borderBottom: `1px solid ${colors.border}`, fontSize: font.md } as const;

export function FactoryCodeTable({
  reloadKey,
  onChanged,
  shipperId,
}: {
  reloadKey: number;
  onChanged: () => void;
  shipperId: string; // 사이드바에서 고른 화주(12/04): 그 화주 자료에 나온 코드만
}) {
  const [rows, setRows] = useState<FactoryCode[] | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [editing, setEditing] = useState<string | null>(null);
  const [value, setValue] = useState("");
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState("");
  const [missing, setMissing] = useState<MissingFactory[] | null>(null);
  const [found, setFound] = useState<{ code: string; items: SiteFactory[] } | null>(null);
  const [open, setOpen] = useState<string | null>(null);

  const load = useCallback(() => {
    if (!shipperId) return;
    setError(null);
    setRows(null);
    getFactories(undefined, shipperId).then(setRows).catch(setError);
    getMissingFactories(shipperId).then(setMissing).catch(() => setMissing(null));
  }, [shipperId]);

  useEffect(() => {
    load();
  }, [load, reloadKey]);

  const search = async (f: FactoryCode) => {
    setBusy(true);
    try {
      setFound({ code: f.code, items: await searchFactorySite(f.name) });
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  };
  const save = async (code: string, expiresOn: string | null, name = "") => {
    setBusy(true);
    try {
      await patchFactoryExpires(code, expiresOn, name);
      setEditing(null);
      setFound(null);
      setMsg(F.saved(code));
      load();
      onChanged();
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  };

  return (
    <section style={{ marginTop: space.lg }}>
      <strong>{F.title}</strong>
      <p style={{ color: colors.muted, fontSize: font.sm, margin: `${space.xs}px 0` }}>{F.note}</p>
      {/* 숫자는 한 줄로 작게(12/07 HS 요청, 정밀검사 실적과 같게) */}
      {rows && (
        <div style={{ display: "flex", gap: space.md, alignItems: "baseline", flexWrap: "wrap", fontSize: font.sm, color: colors.muted, margin: `0 0 ${space.sm}px` }}>
          {[
            { label: REGISTRY.factoryStats.all, value: rows.length, color: colors.primary },
            { label: REGISTRY.stats.valid, value: rows.filter((f) => f.status === "유효").length, color: colors.ok },
            { label: REGISTRY.stats.expired, value: rows.filter((f) => f.status === "만료").length, color: colors.expired },
          ].map((x) => (
            <span key={x.label}>
              {x.label} <b style={{ fontSize: font.md, color: x.color }}>{x.value}</b>
            </span>
          ))}
        </div>
      )}
      {msg && <Notice>{msg}</Notice>}
      {error !== null && <ErrorLine error={error} onRetry={load} />}
      {rows === null && error === null && <Skeleton lines={3} />}
      {rows && rows.length === 0 && <p style={{ color: colors.muted }}>{F.empty}</p>}
      {rows && rows.length > 0 && (
        <table style={{ width: "100%", borderCollapse: "collapse" }}>
          <thead>
            <tr>
              <th style={th}>{F.cols.code}</th>
              <th style={th}>{F.cols.status}</th>
              <th style={th} />
            </tr>
          </thead>
          <tbody>
            {rows.map((f) => {
              const expired = f.status === "만료";
              const isOpen = open === f.code;
              return (
                <Fragment key={f.code}>
                  <tr style={{ color: expired ? colors.expired : colors.text }}>
                    <td style={{ ...td, textDecoration: expired ? "line-through" : "none" }}>{f.code}</td>
                    <td style={td}>
                      <Badge tone={TONE[f.status]}>
                        {f.status === "만료 임박" && f.days_left !== null ? F.soon(f.days_left) : f.status}
                      </Badge>
                    </td>
                    <td style={{ ...td, textAlign: "right" }}>
                      <Button small variant="ghost" aria-haspopup="dialog" onClick={() => setOpen(f.code)}>
                        {REGISTRY.detailOpen}
                      </Button>
                    </td>
                  </tr>
                  {/* [자세히 보기]는 팝업(HS 요청 12/07: 아래로 펼치기 대신) */}
                  {isOpen &&
                    createPortal(
                      <Modal title={`${F.cols.code} ${f.code}`} onClose={() => setOpen(null)}>
                      <div>
                        <dl style={{ display: "grid", gridTemplateColumns: "auto 1fr", gap: `${space.xs}px ${space.md}px`, margin: 0 }}>
                          <dt style={{ color: colors.muted, fontSize: font.sm }}>{F.cols.name}</dt>
                          <dd style={{ margin: 0 }}>{f.name || "-"}</dd>
                          <dt style={{ color: colors.muted, fontSize: font.sm }}>{F.cols.expires}</dt>
                          <dd style={{ margin: 0, textDecoration: expired ? "line-through" : "none" }}>
                            {editing === f.code ? (
                              <span style={{ display: "inline-flex", gap: space.xs }}>
                                <input type="date" value={value} onChange={(e) => setValue(e.target.value)} />
                                <Button small variant="primary" disabled={busy || !value} onClick={() => save(f.code, value)}>
                                  {F.save}
                                </Button>
                                <Button small disabled={busy} onClick={() => save(f.code, null)}>
                                  {F.clear}
                                </Button>
                                <Button small variant="ghost" onClick={() => setEditing(null)}>
                                  {F.cancel}
                                </Button>
                              </span>
                            ) : (
                              <span style={{ display: "inline-flex", gap: space.xs, alignItems: "baseline", flexWrap: "wrap" }}>
                                {f.expires_on ? fmtDate(f.expires_on) : <span style={{ color: colors.needCheck }}>? {F.unknown}</span>}
                                {/* 12/04: 만료일을 불러온 줄은 입력 버튼 숨김 — 못 불러온 줄만 직접 입력(사이트·가명 이름 대비) */}
                                {!f.expires_on && (
                                  <Button
                                    small
                                    variant="ghost"
                                    onClick={() => {
                                      setEditing(f.code);
                                      setValue("");
                                    }}
                                  >
                                    {F.edit}
                                  </Button>
                                )}
                                {!f.expires_on && f.name && (
                                  <Button small variant="ghost" disabled={busy} onClick={() => search(f)}>
                                    {F.search}
                                  </Button>
                                )}
                              </span>
                            )}
                            {found?.code === f.code && (
                              <div style={{ marginTop: space.xs, fontSize: font.sm }}>
                                {found.items.length === 0 && <span style={{ color: colors.muted }}>{F.searchEmpty}</span>}
                                {found.items.map((it) => (
                                  <div key={it.code} style={{ display: "flex", gap: space.xs, alignItems: "baseline", flexWrap: "wrap" }}>
                                    <b>{it.code}</b> {it.name} {it.country && `(${it.country})`} · {F.cols.expires} {it.expires_on || "—"}
                                    {it.address && <span style={{ color: colors.muted }}>{it.address}</span>}
                                    {it.expires_on && (
                                      <Button small variant="primary" disabled={busy} onClick={() => save(f.code, it.expires_on, it.name)}>
                                        {F.pick}
                                      </Button>
                                    )}
                                  </div>
                                ))}
                              </div>
                            )}
                          </dd>
                          <dt style={{ color: colors.muted, fontSize: font.sm }}>{F.cols.source}</dt>
                          <dd style={{ margin: 0, color: colors.muted, fontSize: font.sm }}>{f.source}</dd>
                        </dl>
                      </div>
                      </Modal>,
                      document.body,
                    )}
                </Fragment>
              );
            })}
          </tbody>
        </table>
      )}
      {/* 하단 토글(12/04 LSY): 검역이력에서 업소코드를 못 찾은 제조사 */}
      {missing && (
        <details style={{ marginTop: space.md }}>
          <summary style={{ cursor: "pointer", fontWeight: 700, color: missing.length ? colors.mismatch : colors.muted }}>
            {F.missingTitle(missing.length)}
          </summary>
          <p style={{ fontSize: font.sm, color: colors.muted, margin: `${space.xs}px 0` }}>{F.missingNote}</p>
          {missing.length === 0 ? (
            <Notice>{F.missingEmpty}</Notice>
          ) : (
            <table style={{ width: "100%", borderCollapse: "collapse" }}>
              <thead>
                <tr>
                  <th style={th}>{F.missingCols.name}</th>
                  <th style={th}>{F.missingCols.rows}</th>
                  <th style={th}>{F.missingCols.models}</th>
                </tr>
              </thead>
              <tbody>
                {missing.map((m) => (
                  <tr key={m.name}>
                    <td style={td}>{m.name}</td>
                    <td style={td}>{m.rows}</td>
                    <td style={{ ...td, fontSize: font.sm }}>{m.models.join(", ") || "-"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </details>
      )}
    </section>
  );
}
