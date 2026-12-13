// 백엔드 a3_judge 응답과 같은 타입. 담당: LSY
import type { DeclarationKey, Evidence } from "@/lib/types/history";

export interface FactoryCandidate {
  code: string;
  name?: string;
  address: string;
  status?: string;
  score?: number;
  past?: boolean; // 같은 모델 이전 신고 코드(12/09)
  doc_best?: boolean; // 서류 주소로 뚜렷한 1위(12/09)
}

export interface RecordCandidate {
  record_no: string;
  value: string;
  materials: string[];
  factory_code: string;
  approved_on: string | null;
  expires_on: string | null;
  expired: boolean;
  fits: boolean;
  // 근거 패널용(11/26 백엔드 [개선]): 검사별 통과 여부·빠진 재질·상태·제외 이유
  checks?: Record<string, boolean>;
  missing_materials?: string[];
  status?: "선택" | "후보" | "제외";
  reason?: string;
}

export interface JudgeDetail {
  row_id: string;
  model: string;
  is_part: boolean;
  locked?: boolean;
  material?: { candidates: string[]; evidence: Evidence[]; order?: string[] };
  maker?: {
    candidates: FactoryCandidate[];
    notes: string[];
    address: string;
    /** 고르는 기준(12/01): 주소 일치 최소값·2등과의 차이, 이 화주의 '과거 신고 코드 우선' */
    rule?: { min_score: number; min_gap: number; prefer_past: boolean };
  };
  record?: { candidates: RecordCandidate[]; basis_date?: string; factory?: { code: string; basis: string } };
  past_row_id?: string | null;
  /** 📎 자료 확인: 수입신고서·라벨 재질 나란히 + 다른 점(12/04 LSY) */
  source_review?: string[];
  /** 제조사 미확정일 때 공장별 실적 결론(12/04 LSY) */
  factory_cases?: string[];
}

export interface ItemSheetPreview {
  ok: boolean;
  reasons: string[];
  headers: string[];
  rows: string[][];
  row_ids?: string[]; // rows와 같은 순서
  warnings: string[];
  key: DeclarationKey;
  arrival_date: string | null;
  bl_count: number;
  record_nos: string[];
  bl_nos?: string[]; // 품목사항 공통정보 B/L번호(12/03)
  missing_record_rows: string[];
  record_map?: { record_no: string; items: string[] }[]; // 실적 2개 이상일 때 실적별 품목(12/09)
}

export interface ItemSheetOut {
  file_id: string;
  filename: string;
  warnings: string[];
}

// 품목사항 한꺼번에 내려받기 (HS 요청 11/26)
export type ItemGroupBasis = "material" | "factory" | "product" | "record";

export interface ItemGroup {
  key: string;
  label: string;
  count: number;
  declaration_ids: string[];
  numbers: number[];
}

export interface ItemBulkOut {
  file_id: string;
  filename: string;
  included: { declaration_id: string; number: number; filename: string; rows: number; warnings: string[] }[];
  excluded: { declaration_id: string; number: number; reasons: string[] }[];
}

// 모델 자료(드라이브 서류 접수/{화주}/현품사진 및 한글표시 사항/{모델명}) — 읽기만 (11/27)
export interface ModelDocFile {
  id: string;
  name: string;
  kind: "excel" | "import_decl" | "test_report" | "json" | "image" | "precise" | "folder" | "other";
  score?: number; // 영문 제품명과 겹치는 낱말 수(실적번호 폴더에서 순서용)
  chosen?: boolean; // 담당자가 '이 모델 자료'로 고름(실적번호 폴더)
}

export interface ModelDocs {
  ok: boolean;
  reason: string;
  path: string;
  basis?: "model" | "record"; // 모델명 폴더 / 실적번호 폴더(B사, 12/02)
  folder_url?: string; // 드라이브에서 그 폴더 열기(12/07)
  photo_mode?: string; // 화주 설정 현품 사진 받는 방식: reuse | per_declaration (12/03)
  files: ModelDocFile[];
}
