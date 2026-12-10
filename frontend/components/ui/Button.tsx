"use client";
// 공통 버튼. 담당: 공통(KHS 관리)
import type { ButtonHTMLAttributes, CSSProperties } from "react";

import { colors, font, radius, space } from "@/components/ui/tokens";

// soft: 엑셀 내려받기 버튼(HS 12/10) — 연한 파랑 바탕·파란 글씨·부드러운 그림자, 모양·마우스 올림은 globals.css .btn-soft
type Variant = "primary" | "default" | "danger" | "ghost" | "soft";

const VARIANTS: Record<Variant, CSSProperties> = {
  primary: { background: colors.primary, color: "#fff", borderColor: colors.primary },
  default: { background: colors.bg, color: colors.text, borderColor: colors.border },
  danger: { background: colors.bg, color: colors.mismatch, borderColor: colors.mismatch },
  ghost: { background: "transparent", color: colors.primary, borderColor: "transparent" },
  soft: { color: colors.primary, borderColor: "transparent" },
};

export function Button({
  variant = "default",
  small = false,
  style,
  className,
  ...rest
}: ButtonHTMLAttributes<HTMLButtonElement> & { variant?: Variant; small?: boolean }) {
  return (
    <button
      type="button"
      {...rest}
      className={variant === "soft" ? ["btn-soft", className].filter(Boolean).join(" ") : className}
      style={{
        border: "1px solid",
        borderRadius: radius,
        padding: small ? `2px ${space.sm}px` : `${space.xs + 2}px ${space.md - 2}px`,
        fontSize: small ? font.sm : font.md,
        fontWeight: 600,
        lineHeight: 1.5,
        cursor: rest.disabled ? "not-allowed" : "pointer",
        opacity: rest.disabled ? 0.5 : 1,
        whiteSpace: "nowrap",
        ...VARIANTS[variant],
        ...style,
      }}
    />
  );
}
