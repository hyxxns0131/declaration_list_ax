// 화주 설정 API (A4). 담당: JUJ
import { api } from "@/lib/api/client";
import type { Shipper } from "@/lib/types/core";
import type {
  Catalog,
  DryRunOut,
  ShipperDetail,
  ShipperValues,
} from "@/lib/types/settings";

export const getRules = () =>
  api<{ catalog: Catalog; default: ShipperValues }>("/settings/rules");

export const listShippers = () => api<Shipper[]>("/settings/shippers");

export const getShipper = (id: string) =>
  api<ShipperDetail>(`/settings/shippers/${encodeURIComponent(id)}`);

/** 규칙 버전 기록 결과(AGENTS 5-6). 설정 저장은 이미 끝났고 이 값은 안내용이다(실패해도 저장은 그대로).
 * queued = 연결 문제로 PC에 보관(다음 저장 때 올림). held = core가 아직 못 받는 기록(시작일 미상·신규 화주)을 PC에 보관 */
export interface RuleVersionResult {
  status:
    "unchanged" | "saved" | "queued" | "held" | "failed" | "snapshot_failed";
  message: string;
  version_no?: number | null;
  changed_keys?: string[];
  held_key?: string;
}

export type SaveShipperResult = ShipperDetail & {
  rule_version?: RuleVersionResult;
};

/** validTo = 지금 규칙 기간의 종료 날짜(YYYY-MM-DD, 선택). 규칙이 바뀌는 저장에서만 버전 기록에 들어가고 기록 뒤에는 못 고친다 */
export const saveShipper = (
  id: string,
  settings: ShipperValues,
  validTo?: string,
) =>
  api<SaveShipperResult>(`/settings/shippers/${encodeURIComponent(id)}`, {
    method: "PUT",
    body: JSON.stringify({ settings, valid_to: validTo || null }),
  });

/** 저장 전 경고(HS 결정 12/04 (가)): 확정(확인함·승인) 안 된 행 수 — 규칙 버전 기록엔 개수만 남는다 */
export const getUnconfirmed = (id: string) =>
  api<{ count: number; total: number }>(`/settings/shippers/${encodeURIComponent(id)}/unconfirmed`);

/** 과거 버전 마지막 날 고치기: 원래 줄은 그대로 두고 수정 한 줄 추가(HS 결정 12/04) */
export const fixRuleVersionEnd = (id: string, versionId: number, validTo: string) =>
  api<{ ok: boolean; valid_to?: string; reason?: string; unchanged?: boolean }>(
    `/settings/shippers/${encodeURIComponent(id)}/rule-versions/${encodeURIComponent(String(versionId))}/valid-to`,
    { method: "POST", body: JSON.stringify({ valid_to: validTo }) },
  );

/** PC 보관 기록 마지막 날 고치기(보관 원본 그대로, 이 PC에 수정 줄 추가). local=true = Supabase 연결 대기 — JUJ 12/04 */
export const fixHeldRecordEnd = (id: string, key: string, validTo: string) =>
  api<{
    ok: boolean;
    valid_to?: string;
    reason?: string;
    unchanged?: boolean;
    local?: boolean;
  }>(
    `/settings/shippers/${encodeURIComponent(id)}/rule-versions/held/${encodeURIComponent(key)}/valid-to`,
    { method: "POST", body: JSON.stringify({ valid_to: validTo }) },
  );

/** 신규 화주 미리 검사 결과(형식·중복). 서버는 통관고유부호를 되돌려주지 않는다. A4-1 개편 11/26 */
export interface NewShipperField {
  ok: boolean;
  reason: string | null; // required · format · duplicate · deleted_code · prod_test_blocked · prod_not_ready
  message: string;
}

export interface NewShipperCheck {
  mode: "dev" | "prod";
  code: NewShipperField;
  alias: NewShipperField;
}

/** 신규 화주 등록: 통관고유부호 + 화주 별칭만 보낸다. 내부 id는 서버가 만든다(응답 settings.shipper_id). */
export const createShipper = (customsCode: string, alias: string) =>
  api<ShipperDetail>("/settings/shippers", {
    method: "POST",
    body: JSON.stringify({ customs_code: customsCode, alias }),
  });

/** 추가 전 미리 검사. 부호가 URL·접근 로그에 남지 않게 본문(POST)으로 보낸다. */
export const checkNewShipper = (
  customsCode: string,
  alias: string,
  signal?: AbortSignal,
) =>
  api<NewShipperCheck>("/settings/shippers/check", {
    method: "POST",
    body: JSON.stringify({ customs_code: customsCode, alias }),
    signal,
  });

/** 드라이브 접수 폴더 자동 연결 결과(12/02). 폴더·파일 ID는 오지 않는다. 이름은 서버가 화주명을 가린 값,
 * 화주명 목록이 없으면 name=null(names_hidden=true). 화면 표기상 'A기업'은 'A사'로 바뀌어 온다(화면 마스킹). */
export interface DriveItem {
  name: string | null;
  kind: "folder" | "pdf" | "excel" | "sheet" | "image" | "other";
  depth: number; // 화주 폴더 기준 1=바로 아래 … 3=건별 폴더 안 서류. 폴더 바로 다음에 그 안 항목이 온다
}

export interface DriveFolderAuto {
  status: "connected" | "not_found" | "ambiguous";
  label: string;
  items: DriveItem[];
  truncated: boolean;
  names_hidden: boolean;
}

/** 화주를 고르면 부른다(조회만). 오류 코드: google_login_required·folder_not_configured(409) · google_error(502) · not_found(404) */
export const getDriveFolder = (id: string) =>
  api<DriveFolderAuto>(
    `/settings/shippers/${encodeURIComponent(id)}/drive-folder`,
  );

export const dryRun = (id: string, settings: ShipperValues, blNo?: string) =>
  api<DryRunOut>(`/settings/shippers/${encodeURIComponent(id)}/dry-run`, {
    method: "POST",
    body: JSON.stringify({ settings, bl_no: blNo ?? null }),
  });

/** 화주 삭제(기본 화주 A·B는 409). 파일은 지우지 않고 백업 폴더로 옮긴다. HS 요청 11/25 */
export const deleteShipper = (id: string) =>
  api<{ ok: boolean; shipper_id: string; backup: string }>(
    `/settings/shippers/${encodeURIComponent(id)}`,
    {
      method: "DELETE",
    },
  );

// ── 규칙 버전 보기(⑤, 읽기 전용, AGENTS 5-6). 과거 기록은 현재 설정·행에 쓰지 않는다 ──

/** 결과물 묶음(A3 snapshot): 검역이력(시트 칸 그대로, 빈 배열 = 신고건 사이 빈 행) + 신고건별 품목사항(15칸) */
export interface VersionSnapshot {
  shipper?: string;
  at?: string;
  counts?: { rows?: number; declarations?: number };
  history?: { columns: string[]; rows: string[][] };
  item_sheet?: {
    columns: string[];
    declarations: {
      no: number;
      declaration_id?: string;
      record_nos?: string[];
      rows: string[][];
    }[];
  };
}

export interface RuleChange {
  key: string;
  before: unknown;
  after: unknown;
}

export interface RuleVersionItem {
  id: number;
  version_no: number;
  name: string;
  valid_from: string;
  valid_to: string | null; // 마지막 날: 수정 줄이 있으면 가장 최근 수정 값(HS 결정 12/04)
  valid_to_original?: string | null;
  valid_to_fixes?: { valid_to: string | null; created_at: string | null }[];
  changed: RuleChange[];
  created_at: string;
}

export interface RuleVersionDetail extends RuleVersionItem {
  rules: Record<string, unknown>;
  snapshot: VersionSnapshot;
}

/** ok · empty_or_unreachable(기록이 없거나 조회 실패 — core가 구분 못 함) · unavailable(로그인·설정 없음) ·
 * unsupported_shipper(신규 화주, PM 확인 중) · not_loaded(버전을 못 읽음 — 없거나 조회 실패) · snapshot_failed */
export type RuleVersionViewStatus =
  | "ok"
  | "empty_or_unreachable"
  | "unavailable"
  | "unsupported_shipper"
  | "not_loaded"
  | "snapshot_failed";

/** core가 아직 못 받아 이 PC에 보관한 기록(시작일 미상·신규 화주). started_at = 시작 시각(시간대 포함), 미상이면 null */
/** 마지막 날 수정 줄 한 개. local = 이 PC에만 기록(PC 보관 기록, Supabase 연결 대기) — JUJ 12/04 */
export interface EndFix {
  valid_to: string | null;
  created_at: string | null;
  local?: boolean;
}

/** valid_to = 가장 최근 수정 값, valid_to_original = 처음 값, valid_to_fixes = 수정 줄(오래된 것 먼저) */
export interface HeldRecordItem {
  key: string;
  pseudonym: string | null;
  reasons: ("start_unknown" | "new_shipper")[];
  started_at: string | null;
  start_unknown: boolean;
  valid_to: string | null;
  valid_to_original?: string | null;
  valid_to_fixes?: EndFix[];
  changed: RuleChange[];
  held_at: string;
}

export interface HeldRecordDetail extends HeldRecordItem {
  rules: Record<string, unknown>;
  snapshot: VersionSnapshot;
}

export interface RuleVersionList {
  status: RuleVersionViewStatus;
  message: string;
  versions: RuleVersionItem[];
  pending_count: number;
  held: HeldRecordItem[];
}

export interface HeldRecordOne {
  status: RuleVersionViewStatus;
  message: string;
  version: HeldRecordDetail | null;
}

export interface RuleVersionOne {
  status: RuleVersionViewStatus;
  message: string;
  version: RuleVersionDetail | null;
}

export interface CurrentRuleView {
  status: RuleVersionViewStatus;
  message: string;
  rules_since: string | null;
  rules: Record<string, unknown>;
  snapshot: VersionSnapshot | null;
}

const versionsBase = (id: string) =>
  `/settings/shippers/${encodeURIComponent(id)}/rule-versions`;

export const listRuleVersions = (id: string) =>
  api<RuleVersionList>(versionsBase(id));

export const getCurrentRuleView = (id: string) =>
  api<CurrentRuleView>(`${versionsBase(id)}/current`);

export const getHeldRecord = (id: string, key: string) =>
  api<HeldRecordOne>(`${versionsBase(id)}/held/${encodeURIComponent(key)}`);

export const getRuleVersion = (id: string, versionId: number) =>
  api<RuleVersionOne>(
    `${versionsBase(id)}/${encodeURIComponent(String(versionId))}`,
  );
