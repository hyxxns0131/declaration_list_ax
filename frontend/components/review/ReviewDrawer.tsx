"use client";
// 서류 대조 서랍(오른쪽): 서류별로 읽은 값 나란히 · 원본 열기 · 값 고르기 · [확인함]. 예전 검역 리스트 표의 서랍을 부품으로 뺌(12/06). 담당: KHS
import { ReviewPanel } from "@/components/review/ReviewPanel";
import { Button } from "@/components/ui/Button";
import { colors, space } from "@/components/ui/tokens";
import { T } from "@/lib/text/common";
import { HOME } from "@/lib/text/home";

export function ReviewDrawer({ rowId, onClose, onConfirmed }: { rowId: string; onClose: () => void; onConfirmed: () => void }) {
  return (
    <aside
      aria-label={HOME.review.title}
      style={{
        position: "fixed",
        top: 0,
        right: 0,
        bottom: 0,
        width: "min(920px, 94vw)",
        background: colors.bg,
        boxShadow: "-12px 0 32px rgba(15, 23, 42, 0.18)",
        zIndex: 20,
        overflowY: "auto",
        padding: `${space.sm}px ${space.lg}px ${space.lg}px`,
      }}
    >
      <div style={{ display: "flex", justifyContent: "flex-end" }}>
        <Button small variant="ghost" onClick={onClose} aria-label={HOME.closePanel}>
          ✕ {T.close}
        </Button>
      </div>
      <ReviewPanel key={rowId} rowId={rowId} onConfirmed={onConfirmed} onClose={onClose} />
    </aside>
  );
}
