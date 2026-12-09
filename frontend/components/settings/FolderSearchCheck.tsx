"use client";
// 규칙 설정 › 자료 폴더 검색 기준 [검색 확인](12/07). 담당: JUJ
// 버튼을 누를 때만 서버가 저장된 기준으로 실제 드라이브 검색을 한 번 한다(읽기만, 폴더 1개, 자동 반복 없음).
// 빨간 한 줄: 응답이 ok면 "자료 폴더 검색이 완료되었습니다.", 아니면 "검색 확인 실패: <이유>"(12/09: 이유는 응답 status로만,
// 모르는 status면 이유 없이) — 설정 조회·저장 성공이나 테스트 결과로는 보이지 않는다.
// 화주·선택값이 바뀌거나 다시 확인을 누르면 이전 알림을 지운다. 저장 안 한 변경이 있으면 저장 뒤 확인하도록 막는다.
import { useRef, useState } from "react";

import { Button } from "@/components/ui/Button";
import { colors, font, space } from "@/components/ui/tokens";
import { ApiError } from "@/lib/api/client";
import { checkFolderSearch, type FolderSearchCheck as Result } from "@/lib/api/settings";
import { SETTINGS } from "@/lib/text/settings";

const T = SETTINGS.folderCheck;

type State =
  | { status: "idle" }
  | { status: "running" }
  | { status: "done"; data: Result }
  | { status: "error"; network: boolean };

export function FolderSearchCheck({
  shipperId,
  unsaved,
}: {
  shipperId: string;
  /** 저장하지 않은 변경이 있는지 */
  unsaved: boolean;
}) {
  const [state, setState] = useState<State>({ status: "idle" });
  // 화주·선택값이 바뀌면 부모가 key를 바꿔 새로 그린다(이전 알림 초기화). 다시 확인할 때 늦게 온 이전 응답은 버린다
  const run = useRef(0);
  const busy = useRef(false); // 다시 그리기 전 빠른 두 번 누름도 막는다

  const start = () => {
    if (busy.current || unsaved || !shipperId) return; // 중복 실행 막기
    busy.current = true;
    const mine = ++run.current;
    setState({ status: "running" }); // 이전 알림 초기화
    checkFolderSearch(shipperId)
      .then((data) => {
        if (run.current === mine) setState({ status: "done", data });
      })
      .catch((e: unknown) => {
        const network = e instanceof ApiError && e.code === "network";
        if (run.current === mine) setState({ status: "error", network });
      })
      .finally(() => {
        busy.current = false;
      });
  };

  const line = { fontSize: font.sm, marginTop: space.xs } as const;
  // 결과는 빨간 한 줄만: 저장된 기준의 폴더를 찾음(빈 폴더 포함) → 완료, 그 밖(못 찾음·다른 기준·조회 실패) → 실패
  const ok = state.status === "done" && state.data.ok;
  const failed = state.status === "error" || (state.status === "done" && !state.data.ok);
  const reason =
    state.status === "done" && !state.data.ok
      ? T.reasons[state.data.status]?.(state.data)
      : state.status === "error" && state.network
        ? T.network
        : undefined;

  return (
    <div style={{ marginTop: space.xs }}>
      <Button small onClick={start} disabled={state.status === "running" || unsaved || !shipperId}>
        {state.status === "running" ? T.running : T.button}
      </Button>
      {unsaved && (
        <div role="note" style={{ ...line, color: colors.muted }}>
          {T.saveFirst}
        </div>
      )}
      {(ok || failed) && (
        <div
          role={ok ? "status" : "alert"}
          data-testid="folder-check-result"
          style={{ ...line, color: colors.mismatch, fontWeight: 600 }}
        >
          {ok ? T.done : reason ? `${T.fail}: ${reason}` : T.fail}
        </div>
      )}
    </div>
  );
}
