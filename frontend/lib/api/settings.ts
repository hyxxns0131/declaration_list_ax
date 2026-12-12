// 화주 설정 API (A4). 담당: JUJ
import { api, apiBlob, saveBlob } from "@/lib/api/client";
import type { Shipper } from "@/lib/types/core";
import type {
  Catalog,
  DryRunOut,
  RuleValue,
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
  label?: string | null; // 버전 이름 = 검역이력 엑셀 파일 이름(12/05)
  /** 결과물을 남기지 못한 이유(12/09): no_rows = 처리한 행 없음 · settings_incomplete = 행은 있는데 미설정 때문에 못 만듦(규칙만 기록) */
  result_missing?: "no_rows" | "settings_incomplete" | "snapshot_error" | null;
  /** PC 보관 파일에 쓰지 못해 대기 중인 기록 수(다음 저장 때 먼저 씀, 프로그램을 끄면 사라짐) */
  pending?: number;
}

export type SaveShipperResult = ShipperDetail & {
  rule_version?: RuleVersionResult;
};

/** 설정 저장(저장 확인 팝업에서 [확인하고 적용]을 눌렀을 때만). 규칙 버전 날짜는 서버가 저장 성공 시각으로 자동 기록한다
 *  (회의 결정 12/05: 종료일 입력 없음) */
export const saveShipper = (id: string, settings: ShipperValues, unset?: string[]) =>
  api<SaveShipperResult>(`/settings/shippers/${encodeURIComponent(id)}`, {
    method: "PUT",
    // unset: 아직 고르지 않은 채로 둘 규칙 키(새 화주, 12/08). 그 키의 값(null)은 서버가 저장하지 않는다
    body: JSON.stringify(unset ? { settings, unset } : { settings }),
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

/** 신규 화주 미리 검사 결과(형식·중복). 서버는 통관고유부호를 되돌려주지 않는다. A4-1 개편 11/26 */
export interface NewShipperField {
  ok: boolean;
  reason: string | null; // required · format · too_long · duplicate(사용 중인 화주와 같음) · prod_test_blocked · prod_not_ready
  message: string;
}

export interface NewShipperCheck {
  mode: "dev" | "prod";
  code: NewShipperField;
  name: NewShipperField;
}

/** 신규 화주 등록: 통관고유부호 + 화주명만 보낸다(12/08). 내부 id·가명은 서버가 만든다(응답 settings.shipper_id). */
/** 등록 응답: 화주 설정 + 이어서 한 드라이브 준비 결과(12/11). 드라이브가 실패해도 등록은 성공이다 */
export type CreatedShipper = ShipperDetail & { drive_setup?: DriveSetupResult | null };

export const createShipper = (customsCode: string, shipperName: string) =>
  api<CreatedShipper>("/settings/shippers", {
    method: "POST",
    body: JSON.stringify({ customs_code: customsCode, shipper_name: shipperName }),
  });

/** 추가 전 미리 검사. 부호가 URL·접근 로그에 남지 않게 본문(POST)으로 보낸다. */
export const checkNewShipper = (
  customsCode: string,
  shipperName: string,
  signal?: AbortSignal,
) =>
  api<NewShipperCheck>("/settings/shippers/check", {
    method: "POST",
    body: JSON.stringify({ customs_code: customsCode, shipper_name: shipperName }),
    signal,
  });

/** 드라이브 접수 폴더 자동 연결 결과(12/02). 폴더·파일 ID는 오지 않는다. 이름은 서버가 화주명을 가린 값,
 * 화주명 목록이 없으면 name=null(names_hidden=true). 화면 표기상 'A기업'은 'A사'로 바뀌어 온다(화면 마스킹). */
export interface DriveItem {
  name: string | null;
  kind: "folder" | "pdf" | "excel" | "sheet" | "image" | "other";
  depth: number; // 화주 폴더 기준 1=바로 아래 … 3=건별 폴더 안 서류. 폴더 바로 다음에 그 안 항목이 온다
  /** 처리완료 폴더와 그 안 항목(12/09, 조회용·재처리 대상 아님). 예전 응답에는 없을 수 있다 */
  done?: boolean;
}

export interface DriveFolderAuto {
  /** taken: 맞는 폴더가 다른 화주에 연결됨 · confirm_needed: 자료가 든 폴더라 사용 여부 확인 필요(12/11) */
  status: "connected" | "not_found" | "ambiguous" | "taken" | "confirm_needed";
  /** 화주명 기준 폴더 이름(화면에서 등록한 화주는 입력한 화주명, A사·B사는 예전 이름) */
  label: string;
  /** confirm_needed일 때만: [이 폴더 연결]에 그대로 돌려줄 확인 토큰(폴더 ID 아님) */
  confirm_token?: string;
  /** confirm_needed일 때만: 같은 화주명으로 등록했다 삭제한 화주가 있음(안내 문구용) */
  reregistered?: boolean;
  /** 접수 건: 선적 건 폴더·서류(화주 폴더 바로 아래의 그 밖 항목과 하위). 처리완료 폴더와 하위는 done=true로 끝에 */
  items: DriveItem[];
  /** 제품 자료: '현품사진 및 한글표시 사항' 폴더와 하위(12/08). 접수 건과 겹치지 않는다 */
  product_items: DriveItem[];
  /** 목록에서 뺀 폴더의 기준 이름(결과물·처리완료). 하위 항목도 모두 빠진다 */
  excluded: string[];
  truncated: boolean;
  names_hidden: boolean;
  /** 신규 화주 기본 폴더 준비(12/09). 예전 응답에는 없을 수 있다 */
  base_folders?: BaseFolders;
  /** 신규 화주 드라이브 준비 기록(12/11). null = 준비 대상 아님(A사·B사 등). 예전 응답에는 없을 수 있다 */
  setup?: DriveSetup | null;
}

/** 저장된 드라이브 준비 기록(드라이브를 다시 부르지 않은 값). state=null: 아직 준비한 적 없음 */
export interface DriveSetup {
  state: "ready" | "failed" | null;
  /** 실패 이유 코드 또는 사람 확인이 필요한 상태(not_found·ambiguous·taken·confirm_needed) */
  reason: string;
  at: string | null;
  can_prepare: boolean;
}

/** 드라이브 준비(등록 직후·[다시 시도]) 결과. 폴더 ID는 오지 않는다 */
export interface DriveSetupResult {
  state: "ready" | "failed" | "not_applicable" | "not_found" | "ambiguous" | "taken" | "confirm_needed";
  reason: string;
  /** 화주 폴더 이름(입력한 화주명) */
  label: string;
  /** 이번에 화주 폴더를 새로 만들었는지 */
  folder_created: boolean;
  /** 이번에 만든 기본 폴더 이름 */
  created: string[];
}

/** 신규 화주 기본 폴더(현품사진 및 한글표시 사항·결과물·처리완료) 준비 결과. ready는 세 폴더를 다시 읽어 확인했을 때만.
 *  state=null: 아직 준비 기록 없음 · not_applicable: 기본 화주(A사·B사) · reason: 실패 이유 코드 */
export interface BaseFolders {
  state: "ready" | "failed" | "not_applicable" | null;
  created: string[];
  reason: string;
}

/** 자료 폴더 검색 기준 [검색 확인] 결과(백엔드 a4_settings/folder_search_check). ok=true일 때만 화면이 성공 문구를 보인다 */
export interface FolderSearchCheck {
  /** 12/09: 실패 이유를 실제 응답 기준으로 나눔. 표에 없는 코드가 오면 화면은 기본 실패 문구 */
  status:
    | "ok"
    | "basis_not_set"
    | "folder_not_configured"
    | "login_required"
    | "permission_denied"
    | "drive_error"
    | "busy"
    | "shipper_folder_missing"
    | "shipper_folder_ambiguous"
    | "shipper_folder_taken"
    | "shipper_folder_unconfirmed"
    | "docs_folder_missing"
    | "no_sample_folder"
    | "search_folder_differs"
    | "not_found"
    | "mismatch";
  ok: boolean;
  basis: "model" | "record" | null;
  sample_kind: "model" | "record" | null;
  /** 확인에 쓴 폴더 이름(화주명만 가림). 화주명 목록이 없으면 null */
  sample: string | null;
  /** 연결(또는 이름이 겹친) 화주 폴더 이름(가명, 예: C사·C기업). 폴더 ID는 없음 */
  label: string | null;
  /** 화주 폴더가 없을 때 찾아 본 이름 후보('C사·C기업·C') */
  candidates: string | null;
  folder_found: boolean;
  returned_basis: "model" | "record" | null;
  file_count: number;
  empty: boolean;
}

/** 저장된 기준의 실제 폴더 1개로 실제 드라이브 검색(읽기만). 버튼을 누를 때만 부른다 */
export const checkFolderSearch = (id: string) =>
  api<FolderSearchCheck>(`/settings/shippers/${encodeURIComponent(id)}/folder-search-check`, {
    method: "POST",
  });

/** 화주를 고르면 부른다(조회만). 오류 코드: google_login_required·folder_not_configured(409) · google_error(502) · not_found(404) */
/** [폴더 열기] 이 화주에 연결된 드라이브 폴더 열기 주소(12/09). 주소에는 폴더 ID가 들어 있으므로 새 탭 링크로만 쓰고
 *  화면 글자·안내로 보이지 않는다. 연결 없음·폴더 없음·로그인 필요는 409(code로 구분) */
export interface DriveFolderOpenUrl {
  label: string;
  url: string;
}

export const getDriveFolderOpenUrl = (id: string) =>
  api<DriveFolderOpenUrl>(`/settings/shippers/${encodeURIComponent(id)}/drive-folder/open-url`);

/** 드라이브 준비 [다시 시도](12/11): 등록 때와 같은 준비. 화주명 폴더·기본 폴더 4개 중 없는 것만 만든다(중복 없음) */
export const prepareBaseFolders = (id: string) =>
  api<DriveSetupResult>(`/settings/shippers/${encodeURIComponent(id)}/drive-folder/base-folders`, {
    method: "POST",
  });

/** [이 폴더 연결](12/11): 자료가 든 화주 폴더를 확인하고 연결. 확인한 뒤 폴더가 바뀌었으면 409 confirm_changed */
export const confirmDriveFolder = (id: string, token: string) =>
  api<DriveFolderAuto>(`/settings/shippers/${encodeURIComponent(id)}/drive-folder/confirm`, {
    method: "POST",
    body: JSON.stringify({ token }),
  });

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
  /** 결과물을 남기지 못한 이유(12/09). 없으면 결과물이 기록된 것 */
  empty_reason?: "no_rows" | "settings_incomplete" | "snapshot_error";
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
  valid_from: string | null; // 시작일 미상이면 null(core start_unknown)
  valid_to: string | null; // 마지막 날: 수정 줄이 있으면 가장 최근 수정 값(HS 결정 12/04)
  valid_to_original?: string | null;
  valid_to_fixes?: { valid_to: string | null; created_at: string | null }[];
  changed: RuleChange[];
  created_at: string;
  label: string; // 버전 이름 = 검역이력 엑셀 파일 이름(회의 결정 12/05, 백엔드 versions/naming.py)
  filename: string; // label + .xlsx
  number: number | null; // 이름에 쓰는 번호 = core version_no(PC 보관 기록과 무관, 12/05)
}

export interface RuleVersionDetail extends RuleVersionItem {
  rules: Record<string, unknown>;
  snapshot: VersionSnapshot;
  snapshot_note: string; // 결과물 범위: 확인함·승인 행만 기록 / 미확정 N행 제외(또는 확인 불가)
}

/** ok · empty_or_unreachable(기록이 없거나 조회 실패 — core가 구분 못 함) · unavailable(로그인·설정 없음) ·
 * unsupported_shipper(신규 화주, PM 확인 중) · not_loaded(버전을 못 읽음 — 없거나 조회 실패) · snapshot_failed */
export type RuleVersionViewStatus =
  | "ok"
  | "empty" // 조회는 됐고 기록 0건(12/05)
  | "unreachable" // 연결·로그인·Supabase 문제로 못 읽음 — 기록 없음이 아님(12/05)
  | "empty_or_unreachable" // 예전 응답 값
  | "unavailable"
  | "unsupported_shipper"
  | "not_loaded"
  | "snapshot_failed";

/** core가 아직 못 받아 이 PC에 보관한 기록(시작일 미상·신규 화주). started_at = 시작 시각(시간대 포함), 미상이면 null */
export interface HeldRecordItem {
  key: string;
  pseudonym: string | null;
  reasons: ("start_unknown" | "new_shipper")[];
  started_at: string | null;
  start_unknown: boolean;
  valid_to: string | null;
  changed: RuleChange[];
  held_at: string;
  label: string;
  filename: string;
  number: number | null;
}

export interface HeldRecordDetail extends HeldRecordItem {
  rules: Record<string, unknown>;
  snapshot: VersionSnapshot;
  snapshot_note: string;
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
  label: string; // '<가명>_규칙_현재_<시작일>-진행중'
  filename: string;
  snapshot_note: string; // 지금 행 전체(확정 안 된 행 포함)
}

const versionsBase = (id: string) =>
  `/settings/shippers/${encodeURIComponent(id)}/rule-versions`;

export const listRuleVersions = (id: string) =>
  api<RuleVersionList>(versionsBase(id));

export const getCurrentRuleView = (id: string) =>
  api<CurrentRuleView>(`${versionsBase(id)}/current`);

export const getHeldRecord = (id: string, key: string) =>
  api<HeldRecordOne>(`${versionsBase(id)}/held/${encodeURIComponent(key)}`);

/** 검역이력 엑셀 내려받기(회의 결정 12/05). 파일 이름 = 화면의 버전 이름 + .xlsx.
 *  과거 버전·보관 기록은 그 기록에 보관된 결과물로, 'current'는 지금 행으로 만든다. */
export type VersionRef = "current" | number | `held:${string}`;

export async function downloadVersionHistory(
  id: string,
  ref: VersionRef,
  filename: string,
): Promise<void> {
  const part =
    ref === "current"
      ? "current"
      : typeof ref === "string"
        ? `held/${encodeURIComponent(ref.slice("held:".length))}`
        : encodeURIComponent(String(ref));
  saveBlob(await apiBlob(`${versionsBase(id)}/${part}/history.xlsx`), filename);
}

export const getRuleVersion = (id: string, versionId: number) =>
  api<RuleVersionOne>(
    `${versionsBase(id)}/${encodeURIComponent(String(versionId))}`,
  );

/** '자료 폴더 정리' 파일 1개(12/10 자동 분류): name = 고른 이름([폴더 선택]이면 '폴더/…/파일' 경로, 12/11). JSON은 내용(text)을 같이 보낸다. models·record = 담당자 지정(빈 값이면 자동). 승인일은 보내지 않는다(원본에서만, 12/10 HS).
 * send=false = 이미 배치한 파일(같이 고른 근거로만 쓰고 보내지 않음) */
export interface ReferenceItem {
  name: string;
  text?: string | null;
  models: string[];
  record: string;
  send: boolean;
  sha256?: string; // JSON이 아닌 파일: 내용 확인(inspectReferenceUpload) 결과 키 — 선적서류 종류·B/L 판별(12/10)
  bl?: string; // 선적서류 B/L 담당자 지정(내용 근거와 다르면 서버가 받지 않음)
  place?: ReferencePlace; // 배치 위치 직접 지정(이 파일만). 빈 값 = 자동 분류(12/11)
  place_force?: boolean; // 원본 내용과 다른 지정을 담당자가 재확인함
  other_ok?: boolean; // 다른 화주에 등록된 실적번호를 담당자가 확인함(개발·프로토타입 모드에서만 경고로, 12/11)
}

/** 배치 위치: product 현품사진 및 한글표시 사항 · shipping 선적서류 · "" 자동 */
export type ReferencePlace = "" | "product" | "shipping";

/** 파일·작업 상태: planned 배치 예정, need_check 담당자 확인 필요, saved 새로 업로드, already 이미 배치됨, failed 실패, skipped 미처리 */
export type ReferenceFileStatus = "planned" | "need_check" | "saved" | "already" | "failed" | "skipped";

export interface ReferenceTarget {
  path: string;
  bundle: string;
  status: ReferenceFileStatus;
  reason: string;
  new_folder?: boolean; // 선적서류 B/L 폴더를 새로 만드는지(같은 B/L 폴더가 있으면 재사용 = false)
}

export interface ReferenceFileView {
  name: string;
  kind: string;
  models: string[];
  record: string;
  approved: string;
  evidence: string[];
  copy_name: string;
  status: ReferenceFileStatus;
  reason: string;
  targets: ReferenceTarget[];
  group?: "shipping" | "reference" | "unknown"; // unknown = 배치 위치 확인 필요(12/11) · 선적서류(화주 폴더 / 선적서류 / B/L) · 참고자료(모델·실적 기준)
  bl?: string;
  bl_options?: string[]; // B/L 후보(여러 개라 보류일 때 고르기)
  folder?: string; // [폴더 선택] B/L 폴더 묶음(고른 폴더 경로). 빈 값 = 낱개 파일
  bl_folder?: string; // 실제 B/L 폴더 경로(화주 폴더부터)
  bl_folder_new?: boolean;
  place_note?: string; // 기존 폴더 재사용 근거
  placement?: "product" | "shipping" | "unknown"; // 최종 배치 위치(12/11)
  placed_by?: "auto" | "manual"; // 자동 분류 / 담당자 직접 지정
  place_why?: string; // 배치 위치 근거 한 줄
  conflict?: boolean; // 직접 지정이 원본 내용과 다름 → 재확인 필요
  bundle_key?: string; // 보류 묶음 키(위치:폴더)
  other_owner?: boolean; // 실적번호가 다른 화주에 등록됨
  owner_confirmable?: boolean; // 개발·프로토타입 모드: '확인함'으로 경고만 남기고 저장 가능
  owner_warned?: boolean; // 확인함 → 경고만 남김
  copy_state?: "planned" | "already" | "conflict" | "bad_name"; // 단순 사본: 새로 올림·같은 내용 있음·같은 이름 다른 내용·이름 문제(12/11)
}

/** 단순 사본 저장 목적지(12/11 HS): 고른 파일·폴더 전체를 이 기본 폴더 아래에 그대로 복사 */
export type ReferenceDest = "product" | "shipping";

export interface ReferencePlan {
  basis: string;
  key: string;
  files: ReferenceFileView[];
  file_count: number;
  need_check: number;
  targets: number;
  bundles: { label: string; files: string[] }[];
  // 저장 결과(보낸 파일만): 작업(파일 × 목적지) 기준 개수 + 파일 기준 개수
  saved?: number;
  already?: number;
  failed?: number;
  skipped?: number;
  files_by_status?: Partial<Record<ReferenceFileStatus, number>>;
  dest?: ReferenceDest; // 단순 사본: 고른 목적지
  dest_path?: string; // 단순 사본: 목적지 전체 경로(화주 폴더 / 기본 폴더)
  conflicts?: number; // 단순 사본: 같은 이름·다른 내용이라 두지 않은 파일 수
}

/** 사본 저장 진행 상태(서버가 실제로 처리한 작업 수). 시작 전이면 total 0 */
export interface ReferenceProgress {
  total: number;
  done: number;
  running: boolean;
}

const referenceUploadPath = (id: string) => `/settings/shippers/${encodeURIComponent(id)}/reference-upload`;

/** 파일 내용 확인(JSON 아닌 파일): 선적서류 종류·B/L 근거. 본문은 서버(PC)에만 두고 sha256 키만 돌려받는다(12/10) */
export interface ReferenceInspect {
  name: string;
  sha256: string;
  content_types: string[];
}

/** names = 고른 이름(폴더 선택이면 '폴더/…/파일' 경로, files와 같은 순서) */
export function inspectReferenceUpload(id: string, files: File[], names: string[]) {
  const body = new FormData();
  for (const file of files) body.append("files", file);
  body.set("names", JSON.stringify(names));
  return api<{ files: ReferenceInspect[] }>(`${referenceUploadPath(id)}/inspect`, { method: "POST", body });
}

export const classifyReferenceUpload = (id: string, items: ReferenceItem[]) =>
  api<ReferencePlan>(`${referenceUploadPath(id)}/classify`, { method: "POST", body: JSON.stringify({ items }) });

/** dest가 있으면 그 목적지에 전체 단순 사본(자동 분류 없음, 12/11 HS) */
export const previewReferenceUpload = (id: string, items: ReferenceItem[], dest?: ReferenceDest) =>
  api<ReferencePlan>(`${referenceUploadPath(id)}/preview`, {
    method: "POST",
    body: JSON.stringify(dest ? { items, dest } : { items }),
  });

export const getReferenceUploadProgress = (id: string, key: string) =>
  api<ReferenceProgress>(`${referenceUploadPath(id)}/progress?key=${encodeURIComponent(key)}`);

/** 고른 목록 전체(items)와 보낼 파일(send)만 올린다. 보낸 JSON은 서버가 받은 내용으로 다시 분류한다 */
export function saveReferenceUpload(
  id: string,
  items: ReferenceItem[],
  files: File[],
  names: string[],
  key: string,
  dest?: ReferenceDest,
) {
  const body = new FormData();
  if (dest) body.set("dest", dest);
  for (const file of files) body.append("files", file);
  body.set("names", JSON.stringify(names));
  body.set("key", key);
  body.set("items", JSON.stringify(items));
  return api<ReferencePlan>(referenceUploadPath(id), { method: "POST", body });
}

// ── 새 화주 첫 선적서류 · AI 설정 추천(HS 12/12, 담당 KHS) ─────────────────────────────
/** AI(또는 코드)가 추천한 규칙 값 하나. confidence high만 화면에 초록으로 미리 채운다 */
export interface RuleSuggestion {
  value: RuleValue;
  confidence: "high" | "low";
  evidence: string;
  source: "ai" | "code" | "common";
}

export interface FirstQuestionChoice {
  label: string;
  values: Record<string, RuleValue>;
  /** '있음 + 숫자'처럼 값을 더 받아야 하는 선택지 */
  input?: { key: string; label: string; default?: number };
}

export interface FirstQuestion {
  id: string;
  text: string;
  why: string;
  keys: string[];
  choices: FirstQuestionChoice[];
  /** AI가 확신 없이 낸 추측(참고용) */
  guess?: RuleSuggestion | null;
}

export interface FirstImportResult {
  how?: "drive" | "local";
  bl_no: string;
  rows: number;
  /** 드라이브에서 가져왔을 때 처리완료 이동 결과: moved·already·conflict·error */
  archived?: string;
  warnings?: string[];
}

export interface FirstSetup {
  /** 'AI로 화주 설정하기'로 시작한 화주만 true. false면 화면은 예전 그대로(질문·초록·회색 없음) */
  ai_flow: boolean;
  /** 첫 선적서류를 읽는 중(화면은 몇 초마다 다시 묻는다) */
  reading?: boolean;
  /** 첫 선적서류 처리 실패 이유(다시 올리기 칸에 보임) */
  error?: string;
  has_docs: boolean;
  /** 규칙이 다 정해진 뒤 첫 선적서류를 검역 리스트로 가져온 결과(아직이면 null) */
  imported: FirstImportResult | null;
  /** 지금 첫 선적 건을 검역 리스트로 가져오는 중(서버 기록) — 검역 신고 리스트 화면이 안내·자동 새로 읽기 */
  importing?: boolean;
  bl_no: string;
  ai_used: boolean;
  /** 아직 고르지 않은 규칙 중 확신 높은 추천 → 초록 */
  ai: Record<string, RuleSuggestion>;
  /** 첫 서류로 시작한 화주: AI·질문이 아닌 나머지 미설정 규칙 → 공통 값(회색, 12/12 HS) */
  common: Record<string, { value: RuleValue; evidence: string; source: "common" }>;
  questions: FirstQuestion[];
  hidden: { id: string; text: string; why: string }[];
  facts: { doc_types?: string[]; lines?: number; color_lines?: number; part_lines?: number };
}

export interface FirstDocsOut {
  bl_no: string;
  documents: number;
  doc_types: string[];
  read_warnings: string[];
  drive: { ok: boolean; path?: string; reason?: string };
  setup: FirstSetup;
}

export function uploadFirstDocs(id: string, files: File[]) {
  const body = new FormData();
  for (const file of files) body.append("files", file);
  return api<FirstDocsOut>(`/settings/shippers/${encodeURIComponent(id)}/first-docs`, { method: "POST", body });
}

export type FirstImportOut =
  | ({ status: "done" | "already" } & FirstImportResult)
  | { status: "incomplete" | "not_found" | "failed"; reason: string };

/** 규칙이 다 정해진 뒤(저장 다음): 첫 선적서류 → 검역 리스트 첫 선적 건 → 드라이브 '처리완료' */
export const firstImport = (id: string) =>
  api<FirstImportOut>(`/settings/shippers/${encodeURIComponent(id)}/first-import`, { method: "POST" });

export const getFirstSetup = (id: string) =>
  api<FirstSetup>(`/settings/shippers/${encodeURIComponent(id)}/first-setup`);
