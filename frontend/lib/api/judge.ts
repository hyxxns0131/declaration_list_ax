// 판단·신고건·품목사항 API (A3). 담당: LSY
import { api, apiBlob, qs, saveBlob } from "@/lib/api/client";
import type { Declaration } from "@/lib/types/history";
import type {
  ItemBulkOut,
  ItemGroup,
  ItemGroupBasis,
  ItemSheetOut,
  ItemSheetPreview,
  JudgeDetail,
  ModelDocs,
} from "@/lib/types/judge";

export const getJudge = (rowId: string) =>
  api<JudgeDetail>(`/judge/${encodeURIComponent(rowId)}`);

export const computeDeclarations = (shipperId: string) =>
  api<Declaration[]>(`/judge/declarations${qs({ shipper_id: shipperId })}`, {
    method: "POST",
  });

/** 기업 설정을 바꾼 뒤 재질·제조사·실적 다시 판단(확정 값 유지) */
/** 다시 판단. onlyIfChanged면 행·등록·설정·라벨·날짜가 그대로일 때 건너뜀(탭 4를 열 때, 12/01) */
export const rejudgeShipper = (shipperId: string, onlyIfChanged = false) =>
  api<{ rejudged: number; skipped?: boolean }>(
    `/judge/rejudge${qs({ shipper_id: shipperId, only_if_changed: onlyIfChanged ? "true" : null })}`,
    { method: "POST" },
  );

export interface GoogleSheetOut {
  ok: boolean;
  reason?: string;
  title?: string;
  url?: string;
  rows?: number;
}

/** [AI로 주소 비교] 서류 제조사 주소 ↔ 등록 공장 주소(12/09). 참고 의견만 */
export type FactoryAiOut = {
  ok: boolean;
  pick: string;
  results: { code: string; verdict: "same" | "different" | "unknown"; reason: string }[];
  note: string;
};
export const factoryAi = (rowId: string) =>
  api<FactoryAiOut>(`/judge/${encodeURIComponent(rowId)}/factory-ai`, { method: "POST" });

/** 여러 신고건 → 구글 시트 파일 1개 + 신고건마다 탭(12/09 LSY) */
export type GoogleBookOut = {
  ok: boolean;
  reason?: string;
  title?: string;
  url?: string;
  tabs: { declaration_id: string; ok: boolean; title?: string; url?: string; reason?: string }[];
};
export const createItemGoogleBook = (shipperId: string, groups: { declaration_id: string; row_ids: string[] }[]) =>
  api<GoogleBookOut>("/judge/item-sheet/google-book", {
    method: "POST",
    body: JSON.stringify({ shipper_id: shipperId, groups }),
  });

/** 신고건 1건 → 화주 결과물 폴더(DRIVE_WRITE_FOLDER_ID/{화주}/결과물)에 구글 시트 새로 만들기. 로그인·폴더 없으면 ok=false + reason */
export const createItemGoogleSheet = (
  shipperId: string,
  declarationId: string,
  rowIds: string[] = [],
) =>
  api<GoogleSheetOut>(
    `/judge/item-sheet/google?shipper_id=${encodeURIComponent(shipperId)}&declaration_id=${encodeURIComponent(declarationId)}${rowIds.length ? `&row_ids=${encodeURIComponent(rowIds.join(","))}` : ""}`,
    { method: "POST" },
  );

export const getDeclarations = (shipperId: string) =>
  api<Declaration[]>(`/judge/declarations${qs({ shipper_id: shipperId })}`);

export const previewItemSheet = (rowIds: string[]) =>
  api<ItemSheetPreview>("/judge/item-sheet/preview", {
    method: "POST",
    body: JSON.stringify({ row_ids: rowIds }),
  });

export const createItemSheet = (rowIds: string[]) =>
  api<ItemSheetOut>("/judge/item-sheet", {
    method: "POST",
    body: JSON.stringify({ row_ids: rowIds }),
  });

export async function downloadItemSheet(
  fileId: string,
  filename: string,
): Promise<void> {
  saveBlob(
    await apiBlob(`/judge/item-sheet/${encodeURIComponent(fileId)}`),
    filename,
  );
}

/** 같은 품목끼리 묶음(재질·제조업소·품목·실적번호). 고르기만 하고 신고건을 합치지 않는다. HS 요청 11/26 */
export const getItemGroups = (shipperId: string, groupBy: ItemGroupBasis) =>
  api<ItemGroup[]>(
    `/judge/item-sheet-groups${qs({ shipper_id: shipperId, group_by: groupBy })}`,
  );

/** 전체(아무것도 안 주면) / 고른 신고건 / 고른 묶음 → ZIP(신고건마다 xlsx + 검토용 전체 + 제외됨.txt) */
export const createItemBulk = (
  shipperId: string,
  opts: {
    declarationIds?: string[];
    groupBy?: ItemGroupBasis;
    groups?: string[];
  } = {},
) =>
  api<ItemBulkOut>("/judge/item-sheet/bulk", {
    method: "POST",
    body: JSON.stringify({
      shipper_id: shipperId,
      declaration_ids: opts.declarationIds ?? null,
      group_by: opts.groupBy ?? null,
      groups: opts.groups ?? null,
    }),
  });

export async function downloadItemBulk(
  fileId: string,
  filename: string,
): Promise<void> {
  saveBlob(
    await apiBlob(`/judge/item-sheet/bulk/${encodeURIComponent(fileId)}`),
    filename,
  );
}

/** 검토용 전체 엑셀 1개: 시트 1장에 신고건 사이 빈 행, 막힌 신고건도 이유와 함께. 신고용이 아님(시연 피드백 11/27) */
export async function downloadItemReview(
  shipperId: string,
  filename: string,
  declarationIds: string[] = [],
  rowIds: string[] = [], // 12/08: 각 신고건에서 고른 행만
): Promise<void> {
  const q = qs({
    shipper_id: shipperId,
    declaration_ids: declarationIds.join(",") || null,
    row_ids: rowIds.join(",") || null,
  });
  saveBlob(await apiBlob(`/judge/item-sheet/review${q}`), filename);
}

/** 이미 만든 검역이력 구글 시트 주소(쓰지 않음, 12/11 LSY). */
export const getHistorySheetLink = (shipperId: string) =>
  api<{ ok: boolean; url: string; modified?: string }>(`/judge/history-sheet/link${qs({ shipper_id: shipperId })}`);

/** 구글 시트에서 지워 PC에 보관한 행(12/11 LSY) — 되돌리기용. */
export type SheetDeletedRow = { row_id: string; at: string; bl: string; name: string };
export const listSheetDeleted = (shipperId: string) =>
  api<{ rows: SheetDeletedRow[] }>(`/judge/history-sheet/deleted${qs({ shipper_id: shipperId })}`);
export const restoreSheetDeleted = (shipperId: string, rowId: string) =>
  api<{ ok: boolean }>(
    `/judge/history-sheet/deleted/${encodeURIComponent(rowId)}/restore${qs({ shipper_id: shipperId })}`,
    { method: "POST" },
  );

/** 검토용 전체 엑셀(12/11 LSY): 검역이력 전체(구글 시트와 같은 값·순서). */
export async function downloadHistoryXlsx(shipperId: string, filename: string): Promise<void> {
  saveBlob(await apiBlob(`/judge/history-sheet/xlsx${qs({ shipper_id: shipperId })}`), filename);
}

export interface LabelTerm {
  raw: string;
  code_name: string;
  covered?: boolean; // 맨 바탕 이름('금속제')이 세부 코드명에 이미 들어감(12/09)
  how: string;
}
export interface StoredLabel {
  model: string;
  model_confirmed: boolean;
  model_optional?: boolean; // 실적번호 폴더 라벨: 모델명 없어도 정상(12/09)
  material_text: string;
  code_names: string[];
  unknown: string[];
  terms: LabelTerm[];
  source: string;
  read_at: string;
  notes: string[];
}
export interface LabelView {
  ok?: boolean;
  reason?: string;
  notes?: string[];
  stored: StoredLabel | null;
  maker?: string; // 저장하지 않는 값(읽은 그때만)
  dropped?: number;
  material_now: string;
  label_warning: string;
  maker_doc: string;
}

/** 저장된 라벨 읽기 결과(재질 관련 값만) */
export const getLabel = (rowId: string) =>
  api<LabelView>(`/judge/${encodeURIComponent(rowId)}/label`);
/** [라벨 읽기]: 서버가 모델 폴더 라벨을 읽음(OCR은 Windows PC만). 원본·OCR 글자는 오지 않음 */
export const readLabel = (rowId: string) =>
  api<LabelView>(`/judge/${encodeURIComponent(rowId)}/label/read`, {
    method: "POST",
  });

/** 모델 자료 목록(드라이브 읽기만). 드라이브가 연결되지 않았으면 ok=false + 이유 */
/** 실적번호 폴더(B사)에서 '이 모델 자료' 고르기/빼기 — 파일 id만 PC 안에 기억(12/02) */
export const pickModelDoc = (rowId: string, fileId: string, keep: boolean) =>
  api<{ chosen: string[] }>(
    `/judge/${encodeURIComponent(rowId)}/model-docs/pick`,
    {
      method: "POST",
      body: JSON.stringify({ file_id: fileId, keep }),
    },
  );

export const getModelDocs = (rowId: string) =>
  api<ModelDocs>(`/judge/${encodeURIComponent(rowId)}/model-docs`);

/** 재질 근거 카드 [자세히]: 근거 1건의 원래 값(읽기만, 11/30). */
export type SourceDetail = {
  ok: boolean;
  reason?: string;
  title?: string;
  items?: { label: string; value: string }[];
  table?: { head: string[]; rows: string[][] } | null;
};
export const getSourceDetail = (rowId: string, source: string, ref: string) =>
  api<SourceDetail>(
    `/judge/${encodeURIComponent(rowId)}/source${qs({ source, ref })}`,
  );

/** 검역이력 → 결과물 드라이브 구글 시트(화주별 1개, 한 방향). 최종 확인 표에서 고친 뒤 버튼 없이 부른다(12/01). */
export type HistorySheetOut = {
  ok: boolean;
  reason?: string;
  title?: string;
  url?: string;
  rows?: number;
  at?: string;
  /** 값이 그대로라 시트에 다시 쓰지 않음(12/01) */
  unchanged?: boolean;
};
export const syncHistorySheet = (shipperId: string) =>
  api<HistorySheetOut>(
    `/judge/history-sheet/sync${qs({ shipper_id: shipperId })}`,
    { method: "POST" },
  );

/** 시트 체크박스(A1) 확인: 눌렸으면 체크한 행으로 품목사항 시트를 만들고 체크를 푼다(12/04 LSY). */
export type HistoryChecksOut = {
  ok: boolean;
  reason?: string;
  trigger?: boolean;
  made?: number;
  failed?: string[];
};
export const checkHistorySheet = (shipperId: string) =>
  api<HistoryChecksOut>(
    `/judge/history-sheet/checks${qs({ shipper_id: shipperId })}`,
    { method: "POST" },
  );

/** 신고용 ZIP을 받을 때: 들어간 신고건마다 구글 시트(같은 신고건은 덮어씀, 12/01). */
export type GoogleBulkOut = {
  ok: boolean;
  made: number;
  failed: { declaration_id: string; reason: string }[];
};
export const createItemGoogleSheets = (
  shipperId: string,
  declarationIds: string[],
) =>
  api<GoogleBulkOut>(`/judge/item-sheet/google-bulk`, {
    method: "POST",
    body: JSON.stringify({
      shipper_id: shipperId,
      declaration_ids: declarationIds,
    }),
  });

/** 라벨에서 못 맞춘 표기 → 후보(전에 고른 값, useAi면 AI 후보). 재질 칸은 안 바꿈(12/01) */
export type TermSuggest = {
  term: string;
  remembered: string;
  candidates: { code_name: string; reason: string; how: string }[];
  note: string;
};
export const suggestLabelTerm = (
  shipperId: string,
  term: string,
  useAi = false,
) =>
  api<TermSuggest>(`/judge/label-term/suggest`, {
    method: "POST",
    body: JSON.stringify({ shipper_id: shipperId, term, use_ai: useAi }),
  });
export const rememberLabelTerm = (
  shipperId: string,
  term: string,
  codeName: string,
) =>
  api<{ ok: boolean }>(`/judge/label-memory`, {
    method: "POST",
    body: JSON.stringify({ shipper_id: shipperId, term, code_name: codeName }),
  });
export const forgetLabelTerm = (shipperId: string, term: string) =>
  api<{ ok: boolean }>(
    `/judge/label-memory${qs({ shipper_id: shipperId, term })}`,
    { method: "DELETE" },
  );

/** 공식 재질 코드명 목록(라벨 표기를 담당자가 직접 고를 때, 12/01) */
export const getMaterialNames = () => api<string[]>(`/judge/material-names`);

// 수입신고서 연결(12/04): 이름으로 못 찾은 행을 담당자가 탭 2 신고서와 한 번 연결 → 모델(품목코드)별로 기억
export type ProductChoice = {
  key: string;
  name_en: string;
  name_ko: string;
  materials: string[];
  maker: string;
  maker_code: string;
  receipt_no: string;
  receipt_date: string;
};
export const getProductChoices = (shipperId: string) =>
  api<{ products: ProductChoice[]; links: Record<string, string> }>(
    `/judge/products${qs({ shipper_id: shipperId })}`,
  );
export const linkProduct = (rowId: string, key: string) =>
  api<{ ok: boolean }>(`/judge/${encodeURIComponent(rowId)}/product-link`, {
    method: "POST",
    body: JSON.stringify({ key }),
  });

/** 한번 만든 품목사항 목록(프로그램 안 저장·삭제, 12/07) */
export interface SavedItemSheet {
  id: string;
  shipper_id: string;
  declaration_id: string;
  row_ids: string[];
  name: string;
  saved_at: string;
}
export const listSavedItemSheets = (shipperId: string) =>
  api<SavedItemSheet[]>(
    `/judge/item-sheet/saved?shipper_id=${encodeURIComponent(shipperId)}`,
  );
export const saveItemSheet = (
  shipperId: string,
  declarationId: string,
  rowIds: string[],
) =>
  api<SavedItemSheet>("/judge/item-sheet/saved", {
    method: "POST",
    body: JSON.stringify({
      shipper_id: shipperId,
      declaration_id: declarationId,
      row_ids: rowIds,
    }),
  });
export const deleteSavedItemSheet = (id: string) =>
  api<{ ok: boolean }>(`/judge/item-sheet/saved/${encodeURIComponent(id)}`, {
    method: "DELETE",
  });

/** 재질 구분 드롭다운 한 항목(12/07 LSY). value = 칸에 넣을 글자, label = 공전 원문 구분. */
export type SpecOption = {
  family: string;
  value: string;
  label: string;
  unit: string;
};

/** 재질 구분 드롭다운 목록: 화주 설정 구분표 또는 공전 원문 표. JUJ 기업 설정 '실적별 재질 구분 고정'용. */
export function getSpecOptions(
  shipperId: string,
): Promise<{ source: string; options: SpecOption[] }> {
  return api(`/judge/spec-options${qs({ shipper_id: shipperId })}`);
}

/** 칸 경고 등급 기준(12/08 LSY): 꼭 필요한 칸 목록. 재질 구분은 재질이 4종일 때만 필수 */
export type RequiredColumns = {
  required: string[];
  spec_column: string;
  material_column: string;
  spec_families: string[];
};

export function getRequiredColumns(): Promise<RequiredColumns> {
  return api("/judge/required-columns");
}

// 세트 나눔 행 X(12/09): 하나로 합치기 / 세트 전체 지우기
export const mergeSpecSet = (rowId: string) =>
  api<{ row_id: string; removed: number }>(`/judge/spec-split/${encodeURIComponent(rowId)}/merge`, { method: "POST" });
export const deleteSpecSet = (rowId: string) =>
  api<{ removed: number }>(`/judge/spec-split/${encodeURIComponent(rowId)}/delete-set`, { method: "POST" });

/** 성적서에 없는 시험 항목(비소 등) 담당자 입력(12/09 LSY) → 다시 판단 */
export type ReportItemIn = {
  shipper_id: string;
  record_no: string;
  material: string;
  item: string;
  limit: number;
  result: string;
  memo: string;
};
export const putReportItem = (body: ReportItemIn) =>
  api<{ saved: boolean; rejudged: number }>("/judge/report-items", {
    method: "POST",
    body: JSON.stringify(body),
  });
export const deleteReportItem = (q: { shipper_id: string; record_no: string; material: string; item: string }) =>
  api<{ removed: boolean; rejudged: number }>(`/judge/report-items${qs(q)}`, { method: "DELETE" });
