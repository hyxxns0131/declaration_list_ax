"use client";
// 화주설정 창 상단 화주명 오른쪽 [구글 드라이브로 이동하기](12/10, 예전 사이드바 화주명 옆 📁 버튼을 옮김). 담당: JUJ
// 누르면 그 화주에 연결된 드라이브 폴더를 새 탭으로 연다. 주소는 누를 때마다 서버(open-url: 저장된 연결만, 이름으로 다시
// 찾지 않음, 드라이브는 읽기만)에서 받고, 드라이브 폴더 주소일 때만 연다. 주소·폴더 ID는 화면에 보이지 않는다.
// 팝업 차단을 피하려고 누른 순간 빈 탭을 먼저 열고, 주소를 못 받으면 그 탭을 닫고 이유를 버튼 아래 한 줄로 보인다.
import { useState } from "react";

import { isDriveFolderUrl } from "@/components/settings/driveFolderCache";
import { Button } from "@/components/ui/Button";
import { colors, font } from "@/components/ui/tokens";
import { ApiError } from "@/lib/api/client";
import { getDriveFolderOpenUrl } from "@/lib/api/settings";
import { SETTINGS } from "@/lib/text/settings";

const S = SETTINGS.sidebar;

export function DriveOpenButton({ shipperId, name }: { shipperId: string; name: string }) {
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState("");

  const open = async () => {
    if (busy) return; // 두 번 눌러 탭이 여러 개 열리지 않게
    setMsg("");
    const tab = window.open("", "_blank"); // 누른 순간 열어야 팝업 차단을 피한다
    if (tab) tab.opener = null;
    setBusy(true);
    try {
      const r = await getDriveFolderOpenUrl(shipperId);
      if (!isDriveFolderUrl(r.url)) throw new Error("bad_url");
      if (tab) tab.location.href = r.url;
      else setMsg(S.drivePopupBlocked);
    } catch (e) {
      tab?.close();
      const code = e instanceof ApiError ? e.code : "";
      setMsg(S.driveErrors[code] ?? S.driveErrorDefault);
    } finally {
      setBusy(false);
    }
  };

  return (
    <>
      <Button
        small
        onClick={() => void open()}
        disabled={busy || !shipperId}
        aria-busy={busy}
        aria-label={S.driveAria(name)}
        title={busy ? S.driveOpening : S.driveAria(name)}
        data-testid="drive-open"
      >
        {busy ? S.driveOpening : S.drive}
      </Button>
      {msg && (
        <div
          role="alert"
          data-testid="drive-open-error"
          style={{ flexBasis: "100%", order: 10, fontSize: font.sm, color: colors.text, lineHeight: 1.45 }}
        >
          {msg}
        </div>
      )}
    </>
  );
}
