"use client";
// 왼쪽 사이드바 '화주관리' 버튼 → 팝업(화주 선택·추가·삭제 + 화주별 규칙 설정·저장). 피드백 12/02. 담당: JUJ
// 본문은 규칙 설정 페이지와 같은 ShipperManager(현품사진·재질 순서·드라이브 자동 표시 그대로).
// 사이드바(AuthGate, KHS)는 이 버튼 한 줄만 넣는다.
import { useCallback, useState } from "react";

import { ShipperManager } from "@/components/settings/ShipperManager";
import { Modal } from "@/components/ui/Modal";
import { colors, font, space } from "@/components/ui/tokens";
import { SETTINGS } from "@/lib/text/settings";

const M = SETTINGS.manager;

export function ShipperManagerButton({ open }: { open: boolean }) {
  const [shown, setShown] = useState(false);
  const [dirty, setDirty] = useState(false);
  const onDirtyChange = useCallback((d: boolean) => setDirty(d), []);

  const close = () => {
    // 공통 Modal은 Esc를 window에서 받아, 팝업 안의 창(화주 추가·시험 실행·삭제 확인)에서 Esc를 누르면
    // 이 팝업의 onClose도 같이 불린다. 안쪽 창이 열려 있으면(대화상자 2개 이상) 그 창만 닫히게 무시한다.
    if (document.querySelectorAll('[role="dialog"]').length > 1) return;
    if (dirty && !window.confirm(SETTINGS.leaveConfirm)) return; // 저장하지 않은 규칙 변경이 있으면 묻는다
    setShown(false);
    setDirty(false);
  };

  return (
    <>
      <button
        type="button"
        onClick={() => setShown(true)}
        title={M.button}
        aria-label={M.button}
        style={{
          display: "flex",
          alignItems: "center",
          gap: space.sm,
          width: "100%",
          margin: `${space.xs}px 0`,
          padding: open ? `${space.sm}px ${space.md}px` : `${space.sm}px 0`,
          justifyContent: open ? "flex-start" : "center",
          border: `1px solid ${colors.border}`,
          borderRadius: 8,
          background: colors.bg,
          color: colors.text,
          fontSize: font.md,
          fontWeight: 600,
          cursor: "pointer",
        }}
      >
        <span aria-hidden>⚙</span>
        {open && <span>{M.button}</span>}
      </button>
      {shown && (
        <Modal title={M.title} onClose={close} width={1180}>
          <ShipperManager onDirtyChange={onDirtyChange} />
        </Modal>
      )}
    </>
  );
}
