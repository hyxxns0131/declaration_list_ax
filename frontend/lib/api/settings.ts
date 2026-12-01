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

export const dryRun = (id: string, settings: ShipperValues, blNo?: string) =>
  api<DryRunOut>(`/settings/shippers/${encodeURIComponent(id)}/dry-run`, {
    method: "POST",
    body: JSON.stringify({ settings, bl_no: blNo ?? null }),
  });

/** 드라이브 접수 폴더 아래 폴더 한 개(팀 보안 기준 11/30). 서버가 가명만 돌려준다.
 * shipper = 화주 가명 폴더(고를 수 있음) · system = 처리완료·확인 필요(고를 수 없음)
 * unknown = 허용 목록 밖 폴더: 이름 없이 순번(index)만(고를 수 없음). 폴더 ID는 오지 않는다. */
export interface DriveFolderOption {
  label: string | null;
  kind: "shipper" | "system" | "unknown";
  selectable: boolean;
  index?: number;
}

/** 기업 설정 드롭다운용 폴더 목록(조회만). shipperId를 주면 그 화주의 가명 폴더만 selectable.
 * 오류 코드: folder_not_configured · google_login_required(409) · google_error(502) · not_found(404) */
export const listDriveFolders = (shipperId?: string) =>
  api<{ folders: DriveFolderOption[] }>(
    shipperId ? `/settings/drive-folders?shipper_id=${encodeURIComponent(shipperId)}` : "/settings/drive-folders",
  );

/** 화주에 연결된 드라이브 폴더(가명만). 폴더 ID는 서버 파일에만 있고 오가지 않는다. 팀 협의 11/30 */
export interface DriveFolderLink {
  connected: boolean;
  label: string | null;
}

/** 연결 조회(드라이브 호출 없음). */
export const getDriveFolder = (shipperId: string) =>
  api<DriveFolderLink>(`/settings/shippers/${encodeURIComponent(shipperId)}/drive-folder`);

/** 자기 가명 폴더 연결(가명만 보낸다). 오류 코드: not_own_folder(400) · folder_not_found(404) ·
 * folder_ambiguous(409) · no_alias(409) · busy(503) · invalid_input(422) + 목록 오류 코드 */
export const saveDriveFolder = (shipperId: string, label: string) =>
  api<DriveFolderLink>(`/settings/shippers/${encodeURIComponent(shipperId)}/drive-folder`, {
    method: "PUT",
    body: JSON.stringify({ label }),
  });

/** 화주 삭제(기본 화주 A·B는 409). 파일은 지우지 않고 백업 폴더로 옮긴다. HS 요청 11/25 */
export const deleteShipper = (id: string) =>
  api<{ ok: boolean; shipper_id: string; backup: string }>(`/settings/shippers/${encodeURIComponent(id)}`, {
    method: "DELETE",
  });
