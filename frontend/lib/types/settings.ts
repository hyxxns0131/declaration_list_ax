// 백엔드 a4_settings 응답과 같은 타입. 담당: JUJ
export type RuleValue = boolean | number | string | null | string[] | ShipperException[] | SpecOverride[];

/** 실적별 재질 구분 고정 한 줄(record_spec_overrides, 12/07). 모델명·재질은 비우면 그 실적 전체 */
export interface SpecOverride {
  record_no: string;
  model: string;
  material: string;
  spec: string;
  /** 없음(ShipperException 목록과 함께 읽는 기존 코드가 .key를 읽어도 타입 오류가 나지 않게) */
  key?: undefined;
}

export interface RuleOption {
  value: string | null;
  label: string;
}

export interface RuleDef {
  key: string;
  type: "bool" | "int" | "select" | "multi" | "order" | "select_list" | "text" | "spec_overrides";
  label: string;
  description: string;
  max_length?: number; // text 칸 글자 수 한도
  max_rows?: number; // spec_overrides 줄 수 한도
  options?: RuleOption[];
  fixed?: boolean;
  proposal?: boolean;
  advanced?: boolean;
  exception?: boolean;
}

export interface RuleGroup {
  id: string;
  label: string;
  rules: RuleDef[];
}

export interface Catalog {
  groups: RuleGroup[];
  meta_keys: string[];
}

export interface ShipperException {
  key: string;
  reason: string;
  basis?: string;
  since?: string;
}

export type ShipperValues = Record<string, RuleValue>;

export interface ShipperDetail {
  settings: ShipperValues;
  differs_from_default: string[];
  default: ShipperValues;
  /** 이 화주의 저장소 기본(default.json + 저장소 화주 파일, 화면 저장 값 제외) 12/08 */
  shipper_default?: ShipperValues;
  /** 화면 표시용 화주명(12/08). 규칙 값(settings)이 아니라 저장·규칙 버전에 들어가지 않는다 */
  shipper_name?: string;
  /** 아직 고르지 않은 규칙 키(12/08, 새 화주). 값은 null로 온다 — 직접 고른 '사용 안 함'과 구분 */
  unset_keys?: string[];
  rebuilt?: { bls: number; removed: number; kept: number };
}

export interface DryRunDecl {
  declaration_id: string;
  rows: string[];
  records: string[];
  warnings: string[];
}

export interface DryRunOut {
  source: string;
  before: DryRunDecl[];
  after: DryRunDecl[];
  changed: { key: string; label: string; before: RuleValue; after: RuleValue }[];
  /** 늘 상태를 보이는 스위치(세트 행 나누기, 12/10). split_rows = 세트 나눔 짝 행 수. 예전 서버 응답엔 없을 수 있음 */
  switches?: DryRunSwitch[];
  row_count: { before: number; after: number };
}

export interface DryRunSwitch {
  key: string;
  label: string;
  before: boolean;
  after: boolean;
  split_rows: { before: number; after: number };
}
