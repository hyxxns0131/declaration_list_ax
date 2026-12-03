// 드라이브 검역이력 시트 자동 반영 예약(탭 4·5 공용, 12/01): 값이 바뀌면 부르고, 마지막 호출 뒤 몇 초 조용하면 한 번 덮어쓴다.
// 화주마다 따로 기다린다. 결과는 구독한 화면(최종 확인 표 상태 줄 등)에 알려 준다. 담당: LSY
import { syncHistorySheet } from "@/lib/api/judge";
import type { HistorySheetOut } from "@/lib/api/judge";

export const SYNC_DELAY_MS = 3000;
type State = { state: "waiting" | "busy" | "idle"; out: HistorySheetOut | null };
const timers = new Map<string, number>();
const listeners = new Set<(shipperId: string, s: State) => void>();

const tell = (shipperId: string, s: State) => listeners.forEach((f) => f(shipperId, s));

export function onHistorySync(f: (shipperId: string, s: State) => void): () => void {
  listeners.add(f);
  return () => {
    listeners.delete(f);
  };
}

export function scheduleHistorySync(shipperId: string): void {
  if (!shipperId) return;
  const old = timers.get(shipperId);
  if (old) window.clearTimeout(old);
  tell(shipperId, { state: "waiting", out: null });
  timers.set(
    shipperId,
    window.setTimeout(async () => {
      timers.delete(shipperId);
      tell(shipperId, { state: "busy", out: null });
      try {
        tell(shipperId, { state: "idle", out: await syncHistorySheet(shipperId) });
      } catch (e) {
        tell(shipperId, { state: "idle", out: { ok: false, reason: String((e as Error)?.message ?? e) } });
      }
    }, SYNC_DELAY_MS),
  );
}
