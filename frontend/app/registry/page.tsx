"use client";
// 탭 2. 서류 등록·만료 알림 › 실적 현황 (DESIGN 6-1): 숫자 카드 · 필터 · 실적 표 · 수입신고서·성적서 올리기. 배치만 한다. 담당: YHS
import { useCallback, useEffect, useState } from "react";

import { DeclOverview } from "@/components/registry/DeclOverview";
import { RecordTable } from "@/components/registry/RecordTable";
import { RecordUpload } from "@/components/registry/RecordUpload";
import { Button } from "@/components/ui/Button";
import { Card, PageHeader, StatCard, StatGrid } from "@/components/ui/Card";
import { EmptyState, ErrorLine, Skeleton } from "@/components/ui/StateBox";
import { space } from "@/components/ui/tokens";
import { shippers as getShippers } from "@/lib/api/core";
import { driveImportRegistry, driveItemCodes, getRecords, linkRounds } from "@/lib/api/registry";
import { T } from "@/lib/text/common";
import { REGISTRY } from "@/lib/text/registry";
import type { Shipper } from "@/lib/types/core";
import type { PreciseRecord } from "@/lib/types/registry";
import { SHIPPER_KEY, rememberShipper } from "@/lib/hooks/useShipper";


export default function RegistryPage() {
  const [shippers, setShippers] = useState<Shipper[]>([]);
  const [shipperId, setShipperId] = useState("");
  const [maker, setMaker] = useState("");
  const [model, setModel] = useState("");
  const [status, setStatus] = useState("사용 가능");
  const [records, setRecords] = useState<PreciseRecord[] | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [upload, setUpload] = useState(false);
  const [all, setAll] = useState<PreciseRecord[] | null>(null);
  const [driveMsg, setDriveMsg] = useState("");
  const [driveBusy, setDriveBusy] = useState(false);
  const [overviewKey, setOverviewKey] = useState(0);

  useEffect(() => {
    getShippers()
      .then((list) => {
        setShippers(list);
        const saved = window.localStorage.getItem(SHIPPER_KEY);
        setShipperId(list.find((s) => s.shipper_id === saved)?.shipper_id ?? list[0]?.shipper_id ?? "");
      })
      .catch(setError);
  }, []);

  const load = useCallback(() => {
    if (!shipperId) return;
    setError(null);
    getRecords({ shipperId, maker, model, status })
      .then(setRecords)
      .catch(setError);
    getRecords({ shipperId, status: "" })
      .then(setAll)
      .catch(setError);
  }, [shipperId, maker, model, status]);

  useEffect(() => {
    const t = window.setTimeout(load, 250); // 검색어 입력 중에는 잠깐 기다린다
    return () => window.clearTimeout(t);
  }, [load]);

  const name = shippers.find((s) => s.shipper_id === shipperId)?.display_name ?? shipperId;
  const changed = load;
  // 드라이브 '현품 사진 및 라벨' → 등록(google-test 전용, 12/04)
  const fromDrive = (force = false) => {
    setDriveBusy(true);
    setDriveMsg("드라이브에서 가져오는 중…");
    driveImportRegistry(shipperId, force)
      .then((o) => {
        setDriveMsg(
          o.ok
            ? `[${name}] 드라이브 파일 ${o.found ?? 0}개 중 새 파일 ${o.new ?? 0}개 등록: 제품 ${o.products ?? 0}개, 실적 ${o.records?.length ?? 0}개` +
                (o.sheet_msg ? ` · ${o.sheet_msg} → 실적 ${o.sheet_records?.length ?? 0}개` : "") +
                (o.filled?.length ? ` · 제조업소·재질 빈 실적 ${o.filled.length}개를 수입신고서로 채움` : "") +
                (o.record_dirs?.length ? ` · '정밀 실적' 폴더 ${o.record_dirs.length}개: ${o.record_dirs.join(", ")}` : "") +
                (o.doc_only ? ` (서류검사 신고 ${o.doc_only}건은 기존 실적을 빌려 쓴 건이라 실적으로 세지 않음)` : "") +
                (o.need_record?.length
                  ? ` · 정밀 실적 폴더 없음 - 실적번호 확인 필요 모델 ${o.need_record.length}개: ${o.need_record.slice(0, 10).join(", ")}${o.need_record.length > 10 ? " 외" : ""}`
                  : "") +
                (o.skipped?.length ? `, 건너뜀 ${o.skipped.length}개: ${o.skipped.slice(0, 3).join(" / ")}` : "")
            : `가져오지 못함: ${o.reason ?? ""}`,
        );
        load();
        setOverviewKey((k) => k + 1);
      })
      .catch(() => setDriveMsg("가져오지 못함: 서버 오류"))
      .finally(() => setDriveBusy(false));
  };
  // 선적서류 폴더 '수입신고서' PDF → 품목코드·업소번호(오래 걸려 따로, 12/04). 이미 읽은 파일은 건너뜀
  const fromShipDecl = () => {
    setDriveBusy(true);
    setDriveMsg("선적서류 폴더의 수입신고서를 읽는 중… (처음엔 스캔본 글자 읽기로 오래 걸림, 다음부턴 새 파일만)");
    driveItemCodes(shipperId)
      .then((o) =>
        setDriveMsg(
          o.ok
            ? `[${name}] 선적서류 수입신고서 ${o.files ?? 0}개 중 새로 읽음 ${o.read ?? 0}개 · 품목코드 ${o.codes ?? 0}개 · 해외제조업소 ${o.factories ?? 0}개`
            : `읽지 못함: ${o.reason ?? ""}`,
        ),
      )
      .then(() => {
        load();
        setOverviewKey((k) => k + 1);
      })
      .catch(() => setDriveMsg("읽지 못함: 서버 오류"))
      .finally(() => setDriveBusy(false));
  };
  // 정밀실적마다 유니패스 차수 조회 → 같이 신고된 모델 연결(google-test 전용, 12/04)
  const fromRounds = () => {
    setDriveBusy(true);
    setDriveMsg("유니패스에서 정밀실적 차수를 조회하는 중… (실적마다 여러 번 조회해 오래 걸릴 수 있음)");
    linkRounds(shipperId)
      .then((o) => {
        const added = Object.entries(o.added);
        setDriveMsg(
          o.ok
            ? `[${name}] 유니패스 차수 조회: 실적 ${o.checked}개 확인, 모델 추가 ${added.reduce((n, [, ms]) => n + ms.length, 0)}개` +
                (added.length ? ` (${added.slice(0, 5).map(([no, ms]) => `${no}: ${ms.join(", ")}`).join(" / ")}${added.length > 5 ? " 외" : ""})` : "") +
                (o.failed.length ? ` · 못 찾음 ${o.failed.length}개: ${o.failed.slice(0, 5).join(", ")}` : "")
            : `조회하지 못함: ${o.reason}`,
        );
        load();
        setOverviewKey((k) => k + 1);
      })
      .catch(() => setDriveMsg("조회하지 못함: 서버 오류"))
      .finally(() => setDriveBusy(false));
  };
  const count = (st: string) => (all ? all.filter((r) => r.status === st).length : null);

  return (
    <div>
      <PageHeader
        title={REGISTRY.title}
        sub={REGISTRY.sub}
        actions={
          <>
            <Button disabled={!shipperId || driveBusy} onClick={() => fromDrive()}>
              드라이브에서 가져오기
            </Button>
            <Button disabled={!shipperId || driveBusy} onClick={() => fromDrive(true)}>
              처음부터 다시 가져오기
            </Button>
            <Button disabled={!shipperId || driveBusy} onClick={fromShipDecl}>
              선적서류 수입신고서 읽기(품목코드)
            </Button>
            <Button disabled={!shipperId || driveBusy} onClick={fromRounds}>
              유니패스로 같이 신고된 모델 연결
            </Button>
            <Button variant="primary" disabled={!shipperId} onClick={() => setUpload(true)}>
              {REGISTRY.upload}
            </Button>
          </>
        }
      />
      {driveMsg && <p style={{ margin: `0 0 ${space.sm}px`, fontSize: 13 }}>{driveMsg}</p>}
      <StatGrid>
        <StatCard label={REGISTRY.stats.all} value={all?.length ?? null} tone="info" />
        <StatCard label={REGISTRY.stats.valid} value={count("유효")} tone="ok" />
        <StatCard label={REGISTRY.stats.soon} value={count("만료 임박")} tone="warn" href="/registry/alerts/" />
        <StatCard label={REGISTRY.stats.expired} value={count("만료")} tone="neutral" />
      </StatGrid>
      <Card>
      <div style={{ display: "flex", gap: space.sm, alignItems: "center", flexWrap: "wrap", marginBottom: space.sm }}>
        <select
          value={shipperId}
          onChange={(e) => {
            setShipperId(e.target.value);
            rememberShipper(e.target.value);
          }}
          style={{ padding: space.xs }}
          aria-label={T.shipper}
        >
          {shippers.map((s) => (
            <option key={s.shipper_id} value={s.shipper_id}>
              {s.display_name}
            </option>
          ))}
        </select>
        <input placeholder={REGISTRY.filters.maker} value={maker} onChange={(e) => setMaker(e.target.value)} style={{ padding: space.xs }} />
        <input placeholder={REGISTRY.filters.model} value={model} onChange={(e) => setModel(e.target.value)} style={{ padding: space.xs }} />
        <select value={status} onChange={(e) => setStatus(e.target.value)} style={{ padding: space.xs }} aria-label={REGISTRY.filters.status}>
          <option value="사용 가능">사용 가능(유효·만료 임박)</option>
          <option value="">{REGISTRY.filters.all}</option>
          <option value="유효">유효</option>
          <option value="만료 임박">만료 임박</option>
          <option value="만료">만료</option>
        </select>
      </div>

      {error !== null && <ErrorLine error={error} onRetry={load} />}
      {records === null && error === null && <Skeleton lines={4} />}
      {records && records.length === 0 && (
        <EmptyState
          text={REGISTRY.empty}
          action={
            <Button variant="primary" onClick={() => setUpload(true)}>
              {REGISTRY.upload}
            </Button>
          }
        />
      )}
      {records && records.length > 0 && <RecordTable records={records} onChanged={changed} />}
      {shipperId && <DeclOverview shipperId={shipperId} reloadKey={overviewKey} />}
      </Card>

      {upload && <RecordUpload shipperId={shipperId} shipperName={name} onClose={() => setUpload(false)} onDone={changed} />}
    </div>
  );
}
