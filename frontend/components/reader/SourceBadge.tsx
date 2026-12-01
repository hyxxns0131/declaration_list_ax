"use client";
// 서류 출처 배지(HS 요청 11/30): 글자로 "구글 드라이브" / "직접 올림" / "DB" (색만으로 구분하지 않음). 담당: KHS
import { colors } from "@/components/ui/tokens";
import { SOURCE_LABELS, SOURCE_TIP } from "@/lib/text/reader";

export function SourceBadge({ source }: { source?: string | null }) {
  if (!source) return null;
  const label = SOURCE_LABELS[source] ?? source;
  return (
    <span
      title={SOURCE_TIP}
      aria-label={`출처: ${label}`}
      style={{
        display: "inline-block",
        marginLeft: 6,
        padding: "0 6px",
        borderRadius: 6,
        border: `1px solid ${colors.border}`,
        background: colors.surface,
        color: source === "unknown" ? colors.muted : colors.text,
        fontSize: 11,
        fontWeight: 600,
        lineHeight: "18px",
        whiteSpace: "nowrap",
        verticalAlign: "middle",
      }}
    >
      {label}
    </span>
  );
}
