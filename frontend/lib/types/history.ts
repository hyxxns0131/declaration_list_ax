// 백엔드 core/schema(fields·history·declaration)와 같은 타입. 담당: KHS
import type { DocSource } from "@/lib/types/reader";

export type CellValue = string | number | null;

export type EvidenceSource =
  | "CI"
  | "PL"
  | "BL"
  | "CO"
  | "INTAKE_LIST"
  | "IMPORT_DECL"
  | "TEST_REPORT"
  | "HISTORY"
  | "PHOTO"
  | "LABEL"
  | "UNIPASS"
  | "FX"
  | "RULE"
  | "MANUAL";

export type Flag = "ok" | "mismatch" | "edited" | "need_input" | "need_check";

export interface Evidence {
  source: EvidenceSource;
  ref: string;
  note: string;
}

export interface Field {
  ai_value: CellValue;
  final_value: CellValue;
  evidence: Evidence[];
  flag: Flag;
  memo: string;
}

export type RowStatus = "자료 추가 필요" | "확인 필요" | "반입 전" | "신청 전" | "승인";

export interface HistoryRow {
  row_id: string;
  shipper_id: string;
  declaration_id: string | null;
  is_part: boolean;
  parent_row_id: string | null;
  model: string;
  part_lines: string[];
  status: RowStatus;
  source_doc_ids: string[];
  manual?: boolean; // ③에서 직접 추가한 행(HS 요청 11/27)
  /** 담당자가 ③에서 정한 신고건(옮기기·나누기·합치기, HS 결정 11/30). 자동 묶기가 덮지 않는다 */
  group_override?: string | null;
  group_note?: string;
  cells: Record<string, Field>;
  confirmed: boolean;
  pending: boolean;
}

export interface Badges {
  need_check: number;
  in_progress: number;
  ready: number;
  mismatch: number;
  edited: number;
  approved: number;
  total: number;
  // 검역 리스트 탭 헤더 배지 (0단계)
  need_input: number;
  review_waiting: number;
  manual: number;
  /** 아직 고르지 않은 '서류끼리 다른 값' 수(② 할 일, SAMC 피드백 11/30) */
  to_pick?: number;
  to_pick_rows?: number;
}

/** 단계 표시줄(GET /history/steps). key 순서 = 업무 순서 */
export interface ListStep {
  key: "upload" | "review" | "list";
  done: boolean;
  remaining: number;
  label: string;
}

export interface ListSteps {
  shipments: number;
  rows: number;
  steps: ListStep[];
}

export interface Columns {
  columns: string[];
  color_column: string;
  show_color: boolean | null; // 화주 설정 group_by_color. null = 화주 모름
  hidden: string[];
  default_view: string[];
}

export interface DeclarationKey {
  vessel_key: string;
  factory_code: string;
  material: string;
  color: string | null;
}

export interface Declaration {
  declaration_id: string;
  shipper_id: string;
  key: DeclarationKey;
  row_ids: string[];
  record_nos: string[];
  arrival_date: string | null;
  warnings: string[];
  /** 담당자가 ③에서 정한 신고건(수동 조정) */
  manual?: boolean;
}

export interface ReviewItem {
  item: string;
  CI: CellValue;
  PL: CellValue;
  BL: CellValue;
  UNIPASS?: CellValue; // 모선 항목에만: 유니패스 모선명
  sheet: CellValue;
  cell: string;
  different: boolean;
  // 검역 리스트 탭 2·3단계 (없으면 예전 대조 결과)
  code_different?: boolean;
  ai?: AiCheck | null;
  status?: "일치" | "불일치" | "해결됨" | "비어 있음" | "참고";
  chosen?: { source: PickKey | "manual"; value: CellValue; memo: string; note: string };
  list_diff?: boolean; // 서류끼리는 같고 완성된 리스트 값만 다름
  ref_diff?: boolean; // 서류끼리 다르지만 검역이력 칸에 쓰지 않는 값 → 참고만(HS 결정 11/30)
}

export interface Review {
  row: HistoryRow;
  items: ReviewItem[];
  mismatch_count: number;
  edited_count: number;
  edited: { column: string; sheet: CellValue; program: CellValue; memo: string }[];
  warnings: { column: string; flag: Flag; memo: string; value: CellValue }[];
  documents: { doc_id: string; doc_type: string; filename: string; warnings: string[]; source?: DocSource }[];
  confirmed: boolean;
  /** 1차 확인 화면: 서류별 읽은 값 4묶음(선적 기본·제조사·품목·합계·대조) — HS 요청 12/01 */
  sections?: ReviewSection[];
  /** 새 모델이면 드라이브 모델 폴더의 자료(경로·파일 이름만) — "필요한 것" 안내용 */
  model_docs?: { path: string; files: string[] } | null;
}

export type PanelCol = "CI" | "PL" | "BL" | "CO" | "UNIPASS" | "LIST";
export type PanelState = "일치" | "다름" | "해결됨" | "참고" | "값 없음";
export interface ReviewSection {
  title: string;
  rows: {
    label: string;
    values: Record<PanelCol, CellValue>;
    item: string | null;
    status: PanelState;
    /** 검역 리스트에 들어가는 값과 근거 한 마디(서류 일치 / ○○에서 채택 / 사람이 고름 / 값 없음 / 리스트에 안 씀) */
    final?: { value: CellValue; why: string };
  }[];
}

export interface RefreshResult {
  rows: number;
  judged: number;
  bls: number;
}

// 대조 결과 (GET /history/mismatches, 검역 리스트 탭 2·3단계)
export type DocKey = "CI" | "PL" | "BL";
/** 담당자가 고를 수 있는 값의 출처: 서류 3종 + 유니패스(모선 항목, HS 결정 11/26) */
export type PickKey = DocKey | "UNIPASS";

export interface AiCheck {
  same: boolean;
  what: string;
  typo_doc: DocKey | "";
  suggested: string;
  reason: string;
  confidence: number;
}

export interface MismatchItem {
  row_id: string;
  bl_no: string;
  model: string;
  is_part: boolean;
  item: string;
  cell: string;
  CI: CellValue;
  PL: CellValue;
  BL: CellValue;
  sheet: CellValue;
  code_different: boolean;
  ai: AiCheck | null;
  different: boolean;
  status: "일치" | "불일치" | "해결됨";
  chosen?: { source: PickKey | "manual"; value: CellValue; memo: string; note: string };
}

export interface ResolveChoice {
  item: string;
  source: PickKey | "manual";
  value?: CellValue;
  memo?: string;
}


/** 화면 ② 왼쪽 목록(GET /history/review-rows): 필터 숫자와 목록을 한 결과로 (HS 요청 11/27) */
export interface ReviewRow {
  row_id: string;
  bl: string;
  label: string; // 모델 · (서류마다 다르면) 서류별 모델 · 제품명 · '모델을 읽지 못함'
  name: string; // 제품명(한글, 없으면 영문)
  model: string;
  bl_text: string; // 'B/L 번호' 또는 'B/L 번호 못 찾음 — ①에서 입력'
  parts: number; // 합친 부분품 수
  hint: string; // B/L이 없을 때 구분용 파일 이름
  open: string[]; // 풀리지 않은 대조 항목(쉬운 말)
  done: string[]; // 사람이 고른 항목
  reasons: string[]; // '입력 필요: 재질, 실적' 등
  todo: string; // 카드에 쓰는 할 일 한 줄('서류끼리 다른 값 1개 고르기 · 빈 칸 2개(선적일·재질) — ③에서 입력')
  open_row: boolean;
  done_row: boolean;
}

export interface ReviewRows {
  rows: ReviewRow[];
  counts: { open: number; done: number; all: number };
  by_bl: Record<string, { open_items: number; done_items: number }>;
}
