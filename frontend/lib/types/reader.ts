// 백엔드 a0_reader 응답과 같은 타입. 담당: KHS
export interface PreviewOut {
  files: { filename: string; doc_type: string | null }[];
  required: { doc_type: string; label: string; present: boolean }[];
  missing: string[];
}

export interface DriveStatus {
  ok: boolean;
  reason: string;
}

export interface UploadOut {
  folder_id: string;
  bl_no: string;
  documents: { doc_id: string; doc_type: string; parser: string; warnings: string[]; filename: string }[];
  created: string[];
  updated: string[];
  reupload: boolean;
  missing_docs: string[];
  warnings: string[];
  drive: DriveStatus;
}

// 선적 건 목록 (GET /reader/shipments, 검역 리스트 탭 1단계)
/** 서류 출처: 구글 드라이브 · 직접 올림 · DB · 기록 없음 (HS 요청 11/30) */
export type DocSource = "drive" | "upload" | "db" | "unknown";

export interface ShipmentDoc {
  doc_id: string;
  source: DocSource;
  doc_type: string;
  filename: string;
  parser: string;
  warnings: string[];
  /** 못 읽은 칸 이름(쉬운 말) — 12/01 */
  missing_fields?: string[];
  sources: Record<string, string>;
  values: {
    bl_no: string;
    invoice_no: string;
    doc_date: string;
    vessel: string;
    manufacturer_name: string;
    currency: string;
    total_amount: number | null;
    total_cartons: number | null;
    total_gross_kg: number | null;
    line_count: number;
  };
  lines: {
    model: string;
    description: string;
    qty_per_carton: number | null;
    quantity?: number | null; // 수량(PCS 합계)
    cartons: number | null;
    net_kg: number | null;
    amount: number | null;
    is_part?: boolean;
  }[];
}

export interface Shipment {
  bl_no: string;
  folder_ids: string[];
  documents: Record<string, ShipmentDoc>;
  /** 이 선적 건 서류들의 출처 */
  doc_sources: DocSource[];
  /** 이 화주가 받는 서류(화주 설정 required_docs, CI·PL·B/L 포함) — SAMC 피드백 11/30 */
  required?: string[];
  missing: string[];
  missing_marks: string[];
  status: "자료 추가 필요" | "확인 필요" | "추출 완료";
  uploaded_at: string;
  // 화면 ① 정리(HS 요청 11/27): 서류 상태 글자·다음 할 일
  files: string[];
  row_count: number;
  attention_rows: number;
  locked: boolean;
  doc_states: Record<string, DocState>;
  next: NextStep;
  /** "모델|0·1(부분품)" → 검역 리스트 row_id (품목 표에서 ② 그 행으로) */
  row_ids: Record<string, string>;
}

/** ok 읽음 · missing 없음 · unreadable 값을 못 읽음 · unknown 종류를 모름 · check 일부 확인 필요 */
export type DocState = "ok" | "missing" | "unreadable" | "unknown" | "check";
/** 카드의 버튼 하나: B/L 번호 입력 → 빠진 서류 올리기 → 서류 다시 보기 → 대조 결과 보기 → 끝 */
export type NextStep = "enter_bl" | "upload_missing" | "fix_docs" | "review" | "read_check" | "done";


// ── 서류 가져오기: DB·구글 드라이브 (HS 요청 11/28) ──
export type SourceKind = "db" | "drive";

export interface SourceFile {
  ref: string;
  name: string;
  kind: string;
  size: number;
}

export interface SourceShipment {
  key: string;
  label: string;
  category: string;
  shipper: string;
  files: SourceFile[];
  imported: boolean;
  imported_files: number;
}

export interface SourceListOut {
  ok: boolean;
  reason: string;
  shipments: SourceShipment[];
}

export interface ImportResult {
  label: string;
  files: number;
  status: "imported" | "added" | "skipped" | "failed";
  folder_id: string | null;
  bl_no: string;
  rows: number;
  new_files: number;
  /** 이미 있던 같은 파일의 출처가 바뀐 서류 수(DB → 구글 드라이브) */
  switched?: number;
  warnings: string[];
}

export interface ImportOut {
  ok: boolean;
  reason: string;
  results: ImportResult[];
  ai_note: string;
  switched?: number;
}

export interface SourcesStatus {
  /** enabled=false면 [DB에서 고르기]를 보이지 않는다(드라이브와 겹쳐서, HS 결정 11/30) */
  db: { ok: boolean; enabled?: boolean; reason: string };
  drive: { ok: boolean; reason: string; roots: string[] };
}
