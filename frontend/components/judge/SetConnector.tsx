// 세트 나눔 짝 행 앞의 연결선(12/10 LSY): 글자 '└' 대신 선으로 그린 꺾인 선 — 위 행에서 내려와 이 행으로 꺾임. 담당: LSY
import { colors } from "@/components/ui/tokens";
import { JUDGE } from "@/lib/text/judge";

export function SetConnector() {
  return (
    <span
      aria-label={JUDGE.specSet.childMark}
      title={JUDGE.specSet.childMark}
      style={{
        display: "inline-block",
        width: 12,
        height: 18,
        marginTop: -12, // 위로 올려 위 행 쪽에서 내려오는 것처럼
        marginRight: 6,
        verticalAlign: "middle",
        borderLeft: `2px solid ${colors.primary}`,
        borderBottom: `2px solid ${colors.primary}`,
        borderBottomLeftRadius: 6,
        opacity: 0.55,
        flex: "none",
      }}
    />
  );
}
