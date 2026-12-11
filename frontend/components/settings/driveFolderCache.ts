// 화주설정 › 드라이브 접수 폴더 목록 캐시(12/09). 담당: JUJ
// - 이 브라우저 탭의 메모리에만 둔다(새로고침·앱 재시작이면 비워져 다시 조회). 파일을 내려받지 않고 목록 응답만 기억.
// - 로그인 토큰별로 구분: 지금 토큰이 기억할 때의 토큰과 다르면(로그아웃·다른 사용자) 전부 비운다. 토큰은 메모리 비교에만 쓴다.
// - 화주별로 구분. 연결된(connected) 목록만 기억한다. 오류·폴더 없음(not_found)·여러 개(ambiguous)는 기억하지 않는다.
// - [폴더 열기] 주소도 같은 화주 항목에 함께 둔다(목록과 같은 조회에서 받은 주소만, 다른 화주 주소가 섞이지 않게).
// - 같은 화주로 동시에 부르면 요청 하나를 같이 쓴다(중복 요청 방지).
// - 화주를 지우면 forget(id). 연결 폴더가 바뀌는 것은 [다시 불러오기](서버 자동 연결)로만 일어나고, 그 결과로 항목을 바꾼다.
// - 12/11: 다른 부품(자료 폴더 정리 [사본 저장])이 refresh로 항목을 바꾸면 UPDATED 알림(화주 id)을 보내 목록 화면이 다시 읽게 한다.
import { ApiError, tokenStore } from "@/lib/api/client";
import {
  getDriveFolder,
  getDriveFolderOpenUrl,
  type DriveFolderAuto as DriveResult,
} from "@/lib/api/settings";

export type OpenLink = { url: string; label: string };

/** 항목이 바뀌었다는 알림(window 이벤트, detail = 화주 id) */
export const UPDATED = "drive-folder-cache-updated";

export interface DriveFolderEntry {
  shipperId: string;
  data: DriveResult;
  /** 폴더 열기 주소. 받지 못했으면 null(이유는 linkError 코드) */
  link: OpenLink | null;
  linkError: string | null;
  /** 드라이브에서 목록을 받은 시각(ms) */
  fetchedAt: number;
}

let owner: string | null = null;
const entries = new Map<string, DriveFolderEntry>();
const inflight = new Map<string, Promise<DriveFolderEntry>>();
const tickets = new Map<string, object>(); // 진행 중 요청의 표: forget·사용자 변경 뒤 늦게 온 결과를 기억하지 않게

/** 드라이브 폴더 주소만 링크로 쓴다(다른 주소가 오면 버림) */
export const isDriveFolderUrl = (url: string) =>
  /^https:\/\/drive\.google\.com\/drive\/folders\/[A-Za-z0-9_-]+$/.test(url);

/** 지금 로그인 토큰이 바뀌었으면(로그아웃·사용자 변경) 기억한 것을 모두 비운다 */
function checkOwner(): void {
  const now = tokenStore.get();
  if (now !== owner) {
    entries.clear();
    inflight.clear();
    tickets.clear();
    owner = now;
  }
}

const codeOf = (e: unknown) => (e instanceof ApiError ? e.code : "");

async function fetchLink(shipperId: string): Promise<{ link: OpenLink | null; linkError: string | null }> {
  try {
    const r = await getDriveFolderOpenUrl(shipperId);
    return isDriveFolderUrl(r.url) ? { link: { url: r.url, label: r.label }, linkError: null } : { link: null, linkError: "" };
  } catch (e) {
    return { link: null, linkError: codeOf(e) };
  }
}

/** 기억한 항목(없으면 null). 드라이브를 부르지 않는다 */
export function peek(shipperId: string): DriveFolderEntry | null {
  checkOwner();
  return entries.get(shipperId) ?? null;
}

/** 드라이브에서 새로 조회(목록 → 연결됐으면 열기 주소). 연결된 결과만 기억해 이전 항목을 바꾼다.
 *  실패(예외)면 기억한 항목은 그대로 두고 예외를 그대로 던진다. 같은 화주 요청이 진행 중이면 그것을 같이 쓴다. */
export function refresh(shipperId: string): Promise<DriveFolderEntry> {
  checkOwner();
  const running = inflight.get(shipperId);
  if (running) return running;
  const me = owner;
  const ticket = {};
  tickets.set(shipperId, ticket);
  const job = (async () => {
    const data = await getDriveFolder(shipperId);
    const linkPart = data.status === "connected" ? await fetchLink(shipperId) : { link: null, linkError: null };
    const entry: DriveFolderEntry = { shipperId, data, ...linkPart, fetchedAt: Date.now() };
    // 같은 사용자이고, 그사이 forget(화주 삭제)되지 않았을 때만 기억한다
    if (owner === me && tickets.get(shipperId) === ticket) {
      if (data.status === "connected") entries.set(shipperId, entry);
      else entries.delete(shipperId); // 연결이 없어졌으면 예전 목록도 버린다
      if (typeof window !== "undefined") window.dispatchEvent(new CustomEvent(UPDATED, { detail: shipperId }));
    }
    return entry;
  })().finally(() => {
    if (tickets.get(shipperId) === ticket) {
      tickets.delete(shipperId);
      inflight.delete(shipperId);
    }
  });
  inflight.set(shipperId, job);
  return job;
}

/** 화주 삭제 등: 그 화주 항목을 버린다 */
export function forget(shipperId: string): void {
  entries.delete(shipperId);
  inflight.delete(shipperId);
  tickets.delete(shipperId);
}
