// 재질 칸 색(원본 검역이력 시트처럼, 12/01): 재질 글자가 완전히 같으면 같은 색, 다르면 다른 색.
// 처음 나온 순서대로 10가지 색을 돌려 쓴다. 드라이브 시트(backend history_sheet)도 같은 10색·같은 순서 규칙. 담당: LSY
export const MATERIAL_COLORS = ["#d9ead3", "#fff2cc", "#cfe2f3", "#f4cccc", "#fce5cd", "#d9d2e9", "#d0e0e3", "#ead1dc", "#c9daf8", "#e6e6c2"]; // 연두·노랑·하늘·분홍·주황·보라·청록·자주·파랑·올리브

/** 값 목록(처음 나온 순서) → 값별 색. 빈 값은 색 없음 */
export function materialColorMap(values: string[]): Map<string, string> {
  const out = new Map<string, string>();
  for (const v of values) {
    const k = v.trim();
    if (!k || out.has(k)) continue;
    out.set(k, MATERIAL_COLORS[out.size % MATERIAL_COLORS.length]);
  }
  return out;
}
