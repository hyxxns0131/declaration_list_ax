// 드라이브 검역이력 시트 자동 반영 예약(탭 4·5 공용, 12/01): 값이 바뀌면 부르고, 마지막 호출 뒤 몇 초 조용하면 한 번 덮어쓴다.
// 화주마다 따로 기다린다. 결과는 구독한 화면(최종 확인 표 상태 줄 등)에 알려 준다. 담당: LSY
import { checkHistorySheet, syncHistorySheet } from "@/lib/api/judge";
import type { HistoryChecksOut, HistorySheetOut } from "@/lib/api/judge";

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

// 시트 체크박스 지켜보기(12/04 LSY): 검역이력 표가 열려 있는 동안 몇 초마다 A1 체크를 확인한다.
// 시트를 읽기만 하고, A1이 눌렸을 때만 품목사항을 만든다. 연결이 안 되면(구글 로그인 없음) 조용히 건너뛴다.
export const CHECK_EVERY_MS = 10000;

export function watchSheetChecks(shipperId: string, onMade: (out: HistoryChecksOut) => void): () => void {
  if (!shipperId) return () => {};
  let busy = false;
  const tick = async () => {
    // 12/09 LSY: 시트를 보는 동안 프로그램 탭은 숨겨져 있어서(document.hidden) 예전엔 확인을 건너뛰었음 → 숨겨져도 확인
    if (busy) return;
    busy = true;
    try {
      const out = await checkHistorySheet(shipperId);
      if (out.ok && out.trigger) onMade(out);
    } catch {
      // 서버·구글 연결 문제: 다음 차례에 다시
    } finally {
      busy = false;
    }
  };
  const id = window.setInterval(tick, CHECK_EVERY_MS);
  // 프로그램 탭으로 돌아오면 바로 한 번 확인
  const back = () => {
    if (!document.hidden) void tick();
  };
  document.addEventListener("visibilitychange", back);
  window.addEventListener("focus", back);
  return () => {
    window.clearInterval(id);
    document.removeEventListener("visibilitychange", back);
    window.removeEventListener("focus", back);
  };
}
