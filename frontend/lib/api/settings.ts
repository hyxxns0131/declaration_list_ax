// 화주 설정 API (A4). 담당: JUJ
import { api } from "@/lib/api/client";
import type { Shipper } from "@/lib/types/core";
import type { Catalog, DryRunOut, ShipperDetail, ShipperValues } from "@/lib/types/settings";

export const getRules = () => api<{ catalog: Catalog; default: ShipperValues }>("/settings/rules");

export const listShippers = () => api<Shipper[]>("/settings/shippers");

export const getShipper = (id: string) => api<ShipperDetail>(`/settings/shippers/${encodeURIComponent(id)}`);

export const saveShipper = (id: string, settings: ShipperValues) =>
  api<ShipperDetail>(`/settings/shippers/${encodeURIComponent(id)}`, {
    method: "PUT",
    body: JSON.stringify({ settings }),
  });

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
export const checkNewShipper = (customsCode: string, alias: string, signal?: AbortSignal) =>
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
  api<DriveFolderAuto>(`/settings/shippers/${encodeURIComponent(id)}/drive-folder`);

export const dryRun = (id: string, settings: ShipperValues, blNo?: string) =>
  api<DryRunOut>(`/settings/shippers/${encodeURIComponent(id)}/dry-run`, {
    method: "POST",
    body: JSON.stringify({ settings, bl_no: blNo ?? null }),
  });

/** 화주 삭제(기본 화주 A·B는 409). 파일은 지우지 않고 백업 폴더로 옮긴다. HS 요청 11/25 */
export const deleteShipper = (id: string) =>
  api<{ ok: boolean; shipper_id: string; backup: string }>(`/settings/shippers/${encodeURIComponent(id)}`, {
    method: "DELETE",
  });
