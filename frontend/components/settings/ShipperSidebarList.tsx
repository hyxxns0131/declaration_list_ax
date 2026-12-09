"use client";
// 왼쪽 공통 사이드바의 화주 세로 목록(12/03, 예전 '작업 화주' 상자와 [화주관리] 버튼을 대체). 담당: JUJ
// - 화주명 클릭 = 공통 작업 화주 바꾸기(useShipper.setShipperId, 모든 탭이 같은 값)
// - 화주명 옆 [⚙ 화주설정] = 그 화주의 설정 팝업(ShipperManager 한 화주 모드). 작업 화주는 바꾸지 않는다.
//   두 버튼은 서로 감싸지 않는 별개 버튼이라 클릭이 섞이지 않는다.
// - 화주명 옆 [📁](12/09) = 그 화주에 연결된 드라이브 폴더를 새 탭으로 연다(작업 화주는 바꾸지 않음). 주소는 누를 때마다
//   서버(open-url: 저장된 연결만, 드라이브는 읽기만)에서 받고, 드라이브 폴더 주소일 때만 연다. 주소·폴더 ID는 화면에 보이지 않는다.
//   팝업 차단을 피하려고 누른 순간 빈 탭을 먼저 열고, 주소를 못 받으면 그 탭을 닫고 이유를 목록 아래에 보인다.
// - 목록 아래 [＋ 화주 추가] = 기존 등록 창. 등록·삭제 뒤 notifyShippersChanged로 공통 목록을 바로 다시 읽는다.
//   등록 성공(2차 기업 미팅 12/08): 창을 닫고 목록을 다시 읽은 뒤 새 화주를 작업 화주로 고르고, 그 화주의 설정 팝업을
//   바로 연다(공통 기본 규칙이 들어간 상태). 실패하면 등록 창이 입력값과 오류를 그대로 보이고 설정은 열지 않는다.
// 사이드바(AuthGate, KHS)는 이 부품 한 줄만 넣는다.
// 팝업(설정·추가)은 createPortal로 document.body에 그린다(12/03): 사이드바 안(position: sticky)에 그리면 그 쌓임 맥락에
// 갇혀 오른쪽 화면의 카드가 팝업 위로 올라오기 때문. 공통 Modal은 고치지 않는다. 안쪽 창(시험 실행·삭제 확인)은
// 이 팝업 안에서 그려지므로 같이 body 쪽으로 옮겨지고, DOM 순서상 바깥 팝업보다 위에 온다.
import { type CSSProperties, type ReactNode, useCallback, useState, useSyncExternalStore } from "react";
import { createPortal } from "react-dom";

import { isDriveFolderUrl } from "@/components/settings/driveFolderCache";
import { NewShipperDialog } from "@/components/settings/NewShipperDialog";
import { ShipperManager } from "@/components/settings/ShipperManager";
import { Modal } from "@/components/ui/Modal";
import { colors, font, space } from "@/components/ui/tokens";
import { ApiError } from "@/lib/api/client";
import { getDriveFolderOpenUrl } from "@/lib/api/settings";
import { notifyShippersChanged, useShipper } from "@/lib/hooks/useShipper";
import { SETTINGS } from "@/lib/text/settings";

const S = SETTINGS.sidebar;

const rowBtn: CSSProperties = {
  flex: "1 1 auto",
  minWidth: 0,
  textAlign: "left",
  padding: `${space.sm}px ${space.sm + 2}px`,
  border: "none",
  borderRadius: 10,
  background: "transparent",
  color: colors.heading,
  fontSize: font.md,
  fontWeight: 600,
  cursor: "pointer",
  overflow: "hidden",
  textOverflow: "ellipsis",
  whiteSpace: "nowrap",
};

const gearBtn: CSSProperties = {
  flex: "0 0 auto",
  padding: `2px ${space.xs + 2}px`,
  border: `1px solid ${colors.border}`,
  borderRadius: 8,
  background: colors.bg,
  color: colors.muted,
  fontSize: font.sm,
  cursor: "pointer",
  whiteSpace: "nowrap",
};

const noop = () => () => {};

/** 브라우저에서만 document.body로 옮겨 그린다(정적 export·서버 렌더링 중에는 아무것도 그리지 않음). */
function BodyPortal({ children }: { children: ReactNode }) {
  const isClient = useSyncExternalStore(noop, () => true, () => false);
  return isClient ? createPortal(children, document.body) : null;
}

export function ShipperSidebarList({ open }: { open: boolean }) {
  const { shippers, shipperId, setShipperId, chosen, loaded, error, reload } = useShipper();
  const [settingsFor, setSettingsFor] = useState<string | null>(null);
  const [dirty, setDirty] = useState(false);
  const [adding, setAdding] = useState(false);
  const onDirtyChange = useCallback((d: boolean) => setDirty(d), []);
  const [driveBusy, setDriveBusy] = useState<string | null>(null);
  const [driveMsg, setDriveMsg] = useState<{ id: string; text: string } | null>(null);

  const openDrive = async (id: string) => {
    if (driveBusy) return; // 두 번 눌러 탭이 여러 개 열리지 않게
    setDriveMsg(null);
    const tab = window.open("", "_blank"); // 누른 순간 열어야 팝업 차단을 피한다
    if (tab) tab.opener = null;
    setDriveBusy(id);
    try {
      const r = await getDriveFolderOpenUrl(id);
      if (!isDriveFolderUrl(r.url)) throw new Error("bad_url");
      if (tab) tab.location.href = r.url;
      else setDriveMsg({ id, text: S.drivePopupBlocked });
    } catch (e) {
      tab?.close();
      const code = e instanceof ApiError ? e.code : "";
      setDriveMsg({ id, text: S.driveErrors[code] ?? S.driveErrorDefault });
    } finally {
      setDriveBusy(null);
    }
  };

  const closeSettings = () => {
    // 공통 Modal은 Esc를 window에서 받아, 팝업 안의 창(시험 실행·삭제 확인)에서 Esc를 누르면 이 팝업의 onClose도 불린다.
    // 안쪽 창이 열려 있으면(대화상자 2개 이상) 그 창만 닫히게 무시한다.
    if (document.querySelectorAll('[role="dialog"]').length > 1) return;
    if (dirty && !window.confirm(SETTINGS.leaveConfirm)) return; // 저장하지 않은 규칙 변경이 있으면 묻는다
    setSettingsFor(null);
    setDirty(false);
  };

  const onCreated = async (id: string) => {
    setAdding(false);
    await reload(); // 새 화주 이름이 목록·팝업 제목에 바로 보이게
    notifyShippersChanged(); // 다른 부품의 공통 목록도
    setShipperId(id); // 방금 만든 화주를 작업 화주로
    setDirty(false);
    setSettingsFor(id); // 버튼을 누르지 않아도 그 화주의 화주설정을 바로 연다
  };

  const nameOf = (id: string) => shippers.find((s) => s.shipper_id === id)?.display_name ?? id;
  const active = (id: string) => chosen && id === shipperId;

  return (
    <section aria-label={S.title} style={{ marginBottom: space.md }}>
      {open && (
        <div
          style={{
            fontSize: 11,
            fontWeight: 700,
            letterSpacing: "0.12em",
            color: colors.sidebarText,
            padding: `0 ${space.sm}px`,
            marginBottom: space.xs,
          }}
        >
          {S.title}
          {loaded && !chosen && shippers.length > 0 && (
            <span style={{ marginLeft: space.sm, letterSpacing: 0, fontWeight: 600, color: colors.brand }}>· {S.none}</span>
          )}
        </div>
      )}

      {loaded && error !== null && open && (
        <div role="alert" style={{ fontSize: font.sm, color: colors.muted, padding: `0 ${space.sm}px` }}>
          {S.loadError}
        </div>
      )}
      {loaded && error === null && shippers.length === 0 && open && (
        <div style={{ fontSize: font.sm, color: colors.muted, padding: `0 ${space.sm}px` }}>{S.empty}</div>
      )}

      <ul style={{ listStyle: "none", margin: 0, padding: 0, maxHeight: 260, overflowY: "auto" }}>
        {shippers.map((s) => {
          const on = active(s.shipper_id);
          return (
            <li
              key={s.shipper_id}
              style={{
                display: "flex",
                alignItems: "center",
                gap: space.xs,
                marginBottom: 2,
                borderRadius: 10,
                background: on ? colors.sidebarActive : undefined,
              }}
            >
              <button
                type="button"
                aria-pressed={on}
                aria-label={open ? undefined : s.display_name}
                title={S.pickTitle(s.display_name)}
                onClick={() => setShipperId(s.shipper_id)}
                style={{
                  ...rowBtn,
                  textAlign: open ? "left" : "center",
                  color: on ? colors.sidebarActiveText : colors.heading,
                  fontWeight: on ? 800 : 600,
                }}
              >
                {open ? s.display_name : s.display_name.charAt(0)}
                {open && on && (
                  <span style={{ marginLeft: space.xs, fontSize: 11, fontWeight: 700, color: colors.brand }}>
                    {S.current}
                  </span>
                )}
              </button>
              {open && (
                <button
                  type="button"
                  aria-label={S.driveAria(s.display_name)}
                  title={driveBusy === s.shipper_id ? S.driveOpening : S.driveAria(s.display_name)}
                  aria-busy={driveBusy === s.shipper_id}
                  disabled={driveBusy !== null}
                  onClick={(e) => {
                    e.stopPropagation(); // 화주 선택으로 번지지 않게(작업 화주는 그대로)
                    void openDrive(s.shipper_id);
                  }}
                  style={{ ...gearBtn, cursor: driveBusy ? "wait" : "pointer" }}
                >
                  {S.drive}
                </button>
              )}
              {open && (
                <button
                  type="button"
                  aria-label={S.settingsAria(s.display_name)}
                  title={S.settingsAria(s.display_name)}
                  onClick={(e) => {
                    e.stopPropagation(); // 화주 선택으로 번지지 않게(작업 화주는 그대로)
                    setDirty(false);
                    setSettingsFor(s.shipper_id);
                  }}
                  style={gearBtn}
                >
                  {S.settings}
                </button>
              )}
            </li>
          );
        })}
      </ul>

      {open && driveMsg && (
        <div
          role="alert"
          style={{ fontSize: font.sm, color: colors.text, padding: `${space.xs}px ${space.sm}px`, lineHeight: 1.45 }}
        >
          <strong>{nameOf(driveMsg.id)}</strong> · {driveMsg.text}
        </div>
      )}

      <button
        type="button"
        onClick={() => setAdding(true)}
        aria-label={S.add}
        title={S.add}
        style={{
          display: "block",
          width: "100%",
          marginTop: space.xs,
          padding: `${space.sm}px ${open ? space.sm + 2 : 0}px`,
          border: `1px dashed ${colors.primary}`,
          borderRadius: 10,
          background: colors.bg,
          color: colors.primary,
          fontSize: font.sm,
          fontWeight: 700,
          textAlign: open ? "left" : "center",
          cursor: "pointer",
        }}
      >
        {open ? S.add : "＋"}
      </button>

      {settingsFor && (
        <BodyPortal>
          <Modal title={S.settingsTitle(nameOf(settingsFor))} onClose={closeSettings} width={960}>
            <ShipperManager
              key={settingsFor}
              shipperId={settingsFor}
              onDirtyChange={onDirtyChange}
              onDeleted={() => {
                setDirty(false);
                setSettingsFor(null);
              }}
            />
          </Modal>
        </BodyPortal>
      )}
      {adding && (
        <BodyPortal>
          <NewShipperDialog onClose={() => setAdding(false)} onCreated={(id) => void onCreated(id)} />
        </BodyPortal>
      )}
    </section>
  );
}
