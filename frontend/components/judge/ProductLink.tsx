"use client";
// 수입신고서 연결(12/04, LSY): 자동으로 못 찾은 행을 탭 2 등록 신고서와 연결 → 한글명·영문명·제조사·재질을 그 신고서에서
import { useEffect, useState } from "react";

import { getProductChoices, linkProduct, type ProductChoice } from "@/lib/api/judge";

export default function ProductLink({
  rowId,
  model,
  shipperId,
  onLinked,
}: {
  rowId: string;
  model: string;
  shipperId: string;
  onLinked: () => void;
}) {
  const [items, setItems] = useState<ProductChoice[]>([]);
  const [pick, setPick] = useState("");
  const [msg, setMsg] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    getProductChoices(shipperId)
      .then((r) => {
        setItems(r.products);
        setPick(r.links[model.toUpperCase()] ?? "");
      })
      .catch(() => setMsg("수입신고서 목록을 불러오지 못했습니다."));
  }, [shipperId, model]);

  if (!model) return null;

  const save = async (key: string) => {
    setBusy(true);
    setMsg("");
    try {
      await linkProduct(rowId, key);
      setPick(key);
      setMsg(key ? "연결했습니다. 같은 모델 행을 다시 판단했습니다." : "연결을 풀었습니다.");
      onLinked();
    } catch {
      setMsg("저장하지 못했습니다.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div style={{ border: "1px solid #dbe3ef", borderRadius: 8, padding: 12, margin: "8px 0" }}>
      <b>수입신고서 연결</b>
      <div style={{ fontSize: 13, color: "#555", margin: "4px 0 8px" }}>
        이름으로 못 찾을 때 탭 2의 수입신고서를 골라 주세요. 한글·영문 제품명, 제조사, 재질을 그 신고서에서 가져오고
        같은 모델({model})은 다음에도 자동으로 씁니다.
      </div>
      {items.length === 0 ? (
        <div style={{ fontSize: 13 }}>탭 2에 등록된 수입신고서가 없습니다.</div>
      ) : (
        <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
          <select
            value={pick}
            disabled={busy}
            onChange={(e) => void save(e.target.value)}
            style={{ minWidth: 360, padding: 4 }}
            aria-label="수입신고서 고르기"
          >
            <option value="">— 연결 안 함 —</option>
            {items.map((p) => (
              <option key={p.key} value={p.key}>
                {p.name_en} / {p.name_ko || "한글명 없음"} · {p.materials.join(", ") || "재질 없음"}
                {p.maker ? ` · ${p.maker}` : ""}
              </option>
            ))}
          </select>
        </div>
      )}
      {msg && <div style={{ fontSize: 13, marginTop: 6 }}>{msg}</div>}
    </div>
  );
}
