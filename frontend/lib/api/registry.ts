// 실적·서류 등록·만료 알림 API (A2). 담당: KHS(12/04까지 YHS)
import { api, apiBlob, qs, saveBlob } from "@/lib/api/client";
import type {
  AlertsOut,
  Candidate,
  CommitOut,
  FactoryCode,
  MailPreview,
  PreciseRecord,
  SendOut,
  UploadCandidates,
} from "@/lib/types/registry";

export const getRecords = (filters: { shipperId?: string; maker?: string; model?: string; status?: string }) =>
  api<PreciseRecord[]>(
    `/registry/records${qs({ shipper_id: filters.shipperId, maker: filters.maker, model: filters.model, status: filters.status })}`,
  );

export const patchRecord = (recordNo: string, changes: Partial<PreciseRecord>) =>
  api<PreciseRecord>(`/registry/records/${encodeURIComponent(recordNo)}`, {
    method: "PATCH",
    body: JSON.stringify({ changes }),
  });

export const lookupApproval = (recordNo: string) =>
  api<PreciseRecord>(`/registry/records/${encodeURIComponent(recordNo)}/approval`, { method: "POST" });

export function uploadRegistry(shipperId: string, files: File[]): Promise<UploadCandidates> {
  const form = new FormData();
  form.set("shipper_id", shipperId);
  for (const f of files) form.append("files", f, f.name);
  return api<UploadCandidates>("/registry/upload", { method: "POST", body: form });
}

export const commitRegistry = (uploadId: string, edits: (Partial<Candidate> & { cand_id: string; skip?: boolean })[]) =>
  api<CommitOut>(`/registry/upload/${encodeURIComponent(uploadId)}/commit`, {
    method: "POST",
    body: JSON.stringify({ edits }),
  });

export const getAlerts = (shipperId: string, withinDays?: number) =>
  api<AlertsOut>(`/registry/alerts${qs({ shipper_id: shipperId, within_days: withinDays })}`);

export const previewAlertMail = (shipperId: string) =>
  api<MailPreview>(`/registry/alerts/preview${qs({ shipper_id: shipperId })}`);

// 해외제조업소 코드 갱신 (A2-5)
export const getFactories = (withinDays?: number, shipperId?: string) =>
  api<FactoryCode[]>(`/registry/factories${qs({ within_days: withinDays, shipper_id: shipperId })}`);

export type MissingFactory = { name: string; rows: number; models: string[] };
export const getMissingFactories = (shipperId: string) =>
  api<MissingFactory[]>(`/registry/factories/missing${qs({ shipper_id: shipperId })}`);

export const patchFactory = (code: string, registeredOn: string | null) =>
  api<FactoryCode>(`/registry/factories/${encodeURIComponent(code)}`, {
    method: "PATCH",
    body: JSON.stringify({ registered_on: registeredOn }),
  });

/** 만료일 빈 해외제조업소 코드를 수입식품정보마루에서 채우기(12/04). fixed = 숫자 하나 더 읽힌 코드 → 사이트 코드 */
export const refreshFactories = () =>
  api<{ filled: string[]; failed: string[]; fixed?: { code: string; site_code: string }[]; by_name?: { code: string; site_code: string }[] }>(`/registry/factories/refresh`, {
    method: "POST",
  });

/** 담당자 만료일(직접 입력 또는 업소명 검색 결과에서 고름, 12/04). null = 모름 */
export const patchFactoryExpires = (code: string, expiresOn: string | null, name = "") =>
  api<FactoryCode>(`/registry/factories/${encodeURIComponent(code)}/expires`, {
    method: "PATCH",
    body: JSON.stringify({ expires_on: expiresOn, name }),
  });

export type SiteFactory = { code: string; name: string; country: string; address: string; expires_on: string };
/** 업소명으로 수입식품정보마루 찾기(코드를 잘못 가져온 경우, 12/04) */
export const searchFactorySite = (name: string) =>
  api<SiteFactory[]>(`/registry/factories/search${qs({ name })}`);

export const sendAlerts = (shipperId: string) =>
  api<SendOut>(`/registry/alerts/send${qs({ shipper_id: shipperId })}`, { method: "POST" });

/** 드라이브 '현품 사진 및 라벨' 폴더에서 수입신고서·시험성적서 가져와 등록(google-test 전용, 12/04) */
export interface DriveImportOut {
  ok: boolean;
  reason?: string;
  found?: number;
  new?: number;
  products?: number;
  records?: string[];
  skipped?: string[];
  doc_only?: number; // 서류검사 신고(새 실적 아님)
  record_dirs?: string[]; // 찾은 '정밀 실적' 폴더 번호
  sheet_records?: string[]; // 검역 이력 공유본에서 가져온 실적번호
  sheet_msg?: string;
  filled?: string[]; // 빈 제조업소·재질을 같은 모델 수입신고서로 채운 실적
  need_record?: string[]; // 서류 신고만 있고 실적번호를 못 찾은 모델
}
export const driveImportRegistry = (shipperId: string, force = false) =>
  api<DriveImportOut>(`/registry/drive-import?shipper_id=${encodeURIComponent(shipperId)}${force ? "&force=true" : ""}`, {
    method: "POST",
  });

export type DriveProgress = { stage: "" | "download" | "register" | "item_codes"; done: number; total: number };
/** 드라이브 가져오기 진행 상황(진행 바용, 12/07) */
export const getDriveProgress = (shipperId: string) =>
  api<DriveProgress>(`/registry/drive-progress?shipper_id=${encodeURIComponent(shipperId)}`);

export type ItemCodesOut = { ok: boolean; reason?: string; files?: number; read?: number; codes?: number; factories?: number };
/** 선적서류 폴더의 '수입신고서' PDF → 품목코드 표(오래 걸려 따로, 12/04) */
export const driveItemCodes = (shipperId: string, force = false) =>
  api<ItemCodesOut>(`/registry/drive-item-codes?shipper_id=${encodeURIComponent(shipperId)}${force ? "&force=true" : ""}`, {
    method: "POST",
  });

/** 모델별 수입신고서 전부 + 연결된 실적번호(규칙 확인용, google-test 전용 12/04) */
export type DeclRow = {
  model: string;
  /** 화면에 보일 이름: 모델 코드 또는 영문 제품명 전체(12/04) */
  label?: string;
  receipt_no: string;
  receipt_date: string;
  accepted_date: string;
  inspection_type: string;
  maker_code: string;
  materials: string[];
  record_nos: string[];
  sheet_value?: string; // 검역 이력 공유본 V열 원래 글자(확인용)
  other_receipts?: string[]; // 같은 모델의 다른 접수번호(최신 1줄만 보임)
  guess?: string; // 확인 필요 모델의 규칙 추측 실적 '번호 (승인일)' — 연결 안 함, 보기만
  guess_note?: string;
  status: "실적" | "실적 연결됨" | "확인 필요";
};
export const getOverview = (shipperId: string) =>
  api<DeclRow[]>(`/registry/overview${qs({ shipper_id: shipperId })}`);

// google-test 전용(12/04): 유니패스 차수로 같이 신고된 모델 연결, 담당자 모델↔실적 확정
export type LinkRoundsOut = {
  ok: boolean;
  reason: string;
  checked: number;
  added: Record<string, string[]>;
  failed: string[];
};
export const linkRounds = (shipperId: string, force = false) =>
  api<LinkRoundsOut>(`/registry/link-rounds${qs({ shipper_id: shipperId, ...(force ? { force: "true" } : {}) })}`, {
    method: "POST",
  });
export const confirmModelRecord = (shipperId: string, model: string, recordNo: string) =>
  api<PreciseRecord>(`/registry/overview/confirm`, {
    method: "POST",
    body: JSON.stringify({ shipper_id: shipperId, model, record_no: recordNo }),
  });
export const undoModelRecord = (shipperId: string, model: string, recordNo: string) =>
  api<PreciseRecord>(`/registry/overview/confirm${qs({ shipper_id: shipperId, model, record_no: recordNo })}`, {
    method: "DELETE",
  });

// 실적 관리(엑셀처럼, HS 요청 12/07): 표·칸 저장·xlsx·구글 시트 반영. 칸 순서는 백엔드 records_sheet.COLUMNS 한 곳
/** need = 비어 있어 회색 '확인 필요'로 보일 칸 번호(근거를 못 찾은 칸) */
/** 한 줄 = 모델 × 검체(부품) (HS 요청 12/08). sample = 검체 번호(-1 = 검체 없음), model = 그 줄의 모델 */
export type RecordTableRow = {
  record_no: string;
  status: string;
  values: string[];
  need?: number[];
  soft?: number[];
  sample?: number;
  model?: string;
};
/** 줄 모양(12/07, 회사 실적관리 시트와 같게): 업소 → ■ 재질 띠 → 머리글 → 실적(최신이 위) → 빈 줄 */
export type RecordLine =
  | { kind: "factory"; text: string }
  | { kind: "material"; text: string; spec: string; color: string }
  | { kind: "header"; values: string[] }
  | ({ kind: "row" } & RecordTableRow)
  | { kind: "blank" };
export type RecordTableOut = {
  columns: string[];
  editable: Record<string, string>;
  list_columns: string[];
  lines: RecordLine[];
  counts: { all: number; 유효: number; "만료 임박": number; 만료: number };
};
export const getRecordTable = (shipperId: string) =>
  api<RecordTableOut>(`/registry/records/table${qs({ shipper_id: shipperId })}`);
export type RecordCell = { record_no: string; column: string; value: string; sample?: number; model?: string };
export const saveRecordCells = (shipperId: string, cells: RecordCell[]) =>
  api<{ saved: number }>("/registry/records/cells", {
    method: "POST",
    body: JSON.stringify({ shipper_id: shipperId, cells }),
  });
export async function downloadRecordXlsx(shipperId: string, filename: string): Promise<void> {
  saveBlob(await apiBlob(`/registry/records/xlsx${qs({ shipper_id: shipperId })}`), filename);
}
export type RecordSheetOut = { ok: boolean; reason?: string; title?: string; url?: string; rows?: number; at?: string; pulled?: number; conflicts?: number };
/** 빈 신청일(유니패스)·검체 재질·색상(검역이력)만 채운다. 있는 값은 덮지 않는다(HS 12/07) */
export type RecordFillOut = { filled: Record<string, string[]>; checked: number };
export const fillRecordBlanks = (shipperId: string) =>
  api<RecordFillOut>(`/registry/records/fill-blanks${qs({ shipper_id: shipperId })}`, { method: "POST" });
export const syncRecordSheet = (shipperId: string) =>
  api<RecordSheetOut>(`/registry/records/sheet-sync${qs({ shipper_id: shipperId })}`, { method: "POST" });

/** 기구 및 용기·포장 공전 개정 알림(법제처, HS 요청 12/08) */
export type LawRevision = {
  seq: string;
  name: string;
  no: string;
  kind: string;
  issued: string;
  effective: string;
  url: string;
  found_at: string;
  confirmed_at: string;
  baseline?: boolean;
};
export type LawWatchOut = { law: string; unconfirmed: LawRevision[]; recent: LawRevision[]; checked_at: string; error: string };
export const getLawWatch = (refresh = false) => api<LawWatchOut>(`/registry/law-watch${qs({ refresh: refresh || undefined })}`);
export const confirmLawRevision = (seq: string, on: boolean) =>
  api<LawWatchOut>(`/registry/law-watch/${encodeURIComponent(seq)}/confirm`, {
    method: "POST",
    body: JSON.stringify({ on }),
  });
/** 알림 줄 [?] 요약: 대상 재질·우리 재질·기준·주요 내용(공전 API + 법제처, HS 요청 12/08) */
export type LawSummary = {
  related: boolean;
  head: string;
  target: string;
  ours: string;
  items: { category: string; lines: string[] }[];
  main: string;
  source: string;
};
export const getLawSummary = (seq: string) => api<LawSummary>(`/registry/law-watch/${encodeURIComponent(seq)}/summary`);
