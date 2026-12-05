"use client";
// 탭 2. 서류 등록·만료 알림 › 실적 현황 (DESIGN 6-1): 숫자 카드 · 필터 · 실적 표 · 수입신고서·성적서 올리기. 배치만 한다. 담당: YHS
import { useCallback, useEffect, useMemo, useState } from "react";

import { DeclOverview } from "@/components/registry/DeclOverview";
import {
  RecordFilter,
  emptyRecordFilter,
  passesRecord,
  recordOptions,
} from "@/components/registry/RecordFilter";
import type { RecordFilterState } from "@/components/registry/RecordFilter";
import { RecordTable } from "@/components/registry/RecordTable";
import { RecordUpload } from "@/components/registry/RecordUpload";
import { Button } from "@/components/ui/Button";
import { Card, PageHeader, StatCard, StatGrid } from "@/components/ui/Card";
import { EmptyState, ErrorLine, Skeleton } from "@/components/ui/StateBox";
import { colors, space } from "@/components/ui/tokens";
import {
  driveImportRegistry,
  driveItemCodes,
  getRecords,
  linkRounds,
} from "@/lib/api/registry";
import { REGISTRY } from "@/lib/text/registry";
import type { PreciseRecord } from "@/lib/types/registry";
import { useShipper } from "@/lib/hooks/useShipper";

export default function RegistryPage() {
  // 화주는 사이드바 '화주' 목록에서만 바꾼다(12/04 통일)
  const { shippers, shipperId, error: shipperError } = useShipper();
  // 거르기(12/04): 탭 4와 같은 모양, 화면에서만 거름
  const [filter, setFilter] = useState<RecordFilterState>(emptyRecordFilter);
  const [error, setError] = useState<unknown>(null);
  const [upload, setUpload] = useState(false);
  const [all, setAll] = useState<PreciseRecord[] | null>(null);
  const [driveMsg, setDriveMsg] = useState("");
  const [shipMsg, setShipMsg] = useState(""); // 선적서류 수입신고서(품목코드) 결과는 따로 한 줄
  const [driveBusy, setDriveBusy] = useState(false);
  const [overviewKey, setOverviewKey] = useState(0);

  useEffect(() => {
    if (shipperError) setError(shipperError);
  }, [shipperError]);

  const load = useCallback(() => {
    if (!shipperId) return;
    setError(null);
    getRecords({ shipperId, status: "" }).then(setAll).catch(setError);
  }, [shipperId]);
  const records = useMemo(
    () => (all ? all.filter((r) => passesRecord(r, filter)) : null),
    [all, filter],
  );

  useEffect(() => {
    const t = window.setTimeout(load, 250); // 검색어 입력 중에는 잠깐 기다린다
    return () => window.clearTimeout(t);
  }, [load]);

  const name =
    shippers.find((s) => s.shipper_id === shipperId)?.display_name ?? shipperId;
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
                (o.sheet_msg
                  ? ` · ${o.sheet_msg} → 실적 ${o.sheet_records?.length ?? 0}개`
                  : "") +
                (o.filled?.length
                  ? ` · 제조업소·재질 빈 실적 ${o.filled.length}개를 수입신고서로 채움`
                  : "") +
                (o.record_dirs?.length
                  ? ` · '정밀 실적' 폴더 ${o.record_dirs.length}개: ${o.record_dirs.join(", ")}`
                  : "") +
                (o.doc_only
                  ? ` (서류검사 신고 ${o.doc_only}건은 기존 실적을 빌려 쓴 건이라 실적으로 세지 않음)`
                  : "") +
                (o.need_record?.length
                  ? ` · 정밀 실적 폴더 없음 - 실적번호 확인 필요 모델 ${o.need_record.length}개: ${o.need_record.slice(0, 10).join(", ")}${o.need_record.length > 10 ? " 외" : ""}`
                  : "") +
                (o.skipped?.length
                  ? `, 건너뜀 ${o.skipped.length}개: ${o.skipped.slice(0, 3).join(" / ")}`
                  : "")
            : `가져오지 못함: ${o.reason ?? ""}`,
        );
        load();
        setOverviewKey((k) => k + 1);
        if (o.ok) window.setTimeout(fromShipDecl, 0); // 12/04: 버튼 하나로 — 품목코드도 이어서(이미 읽은 파일은 건너뜀)
      })
      .catch(() => setDriveMsg("가져오지 못함: 서버 오류"))
      .finally(() => setDriveBusy(false));
  };
  // 선적서류 폴더 '수입신고서' PDF → 품목코드·업소번호(오래 걸려 따로, 12/04). 이미 읽은 파일은 건너뜀
  const fromShipDecl = () => {
    setDriveBusy(true);
    setShipMsg(
      "선적서류 폴더의 수입신고서를 읽는 중… (처음엔 스캔본 글자 읽기로 오래 걸림, 다음부턴 새 파일만)",
    );
    driveItemCodes(shipperId)
      .then((o) =>
        setShipMsg(
          o.ok
            ? `[${name}] 선적서류 수입신고서 ${o.files ?? 0}개 중 새로 읽음 ${o.read ?? 0}개 · 품목코드 ${o.codes ?? 0}개 · 해외제조업소 ${o.factories ?? 0}개`
            : `선적서류 수입신고서 읽지 못함: ${o.reason ?? ""}`,
        ),
      )
      .then(() => {
        load();
        setOverviewKey((k) => k + 1);
      })
      .catch(() => setShipMsg("선적서류 수입신고서 읽지 못함: 서버 오류"))
      .finally(() => setDriveBusy(false));
  };
  // 정밀실적마다 유니패스 차수 조회 → 같이 신고된 모델 연결(google-test 전용, 12/04)
  const fromRounds = () => {
    setDriveBusy(true);
    setDriveMsg(
      "유니패스에서 정밀실적 차수를 조회하는 중… (실적마다 여러 번 조회해 오래 걸릴 수 있음)",
    );
    linkRounds(shipperId)
      .then((o) => {
        const added = Object.entries(o.added);
        setDriveMsg(
          o.ok
            ? `[${name}] 유니패스 차수 조회: 실적 ${o.checked}개 확인, 모델 추가 ${added.reduce((n, [, ms]) => n + ms.length, 0)}개` +
                (added.length
                  ? ` (${added
                      .slice(0, 5)
                      .map(([no, ms]) => `${no}: ${ms.join(", ")}`)
                      .join(" / ")}${added.length > 5 ? " 외" : ""})`
                  : "") +
                (o.failed.length
                  ? ` · 못 찾음 ${o.failed.length}개: ${o.failed.slice(0, 5).join(", ")}`
                  : "")
            : `조회하지 못함: ${o.reason}`,
        );
        load();
        setOverviewKey((k) => k + 1);
      })
      .catch(() => setDriveMsg("조회하지 못함: 서버 오류"))
      .finally(() => setDriveBusy(false));
  };
  const count = (st: string) =>
    all ? all.filter((r) => r.status === st).length : null;

  return (
    <div>
      <PageHeader
        title={name ? `${REGISTRY.title} · ${name}` : REGISTRY.title} // 지금 화주(사이드바)를 제목에(12/04)
        sub={REGISTRY.sub}
        actions={
          <>
            <Button
              disabled={!shipperId || driveBusy}
              onClick={() => fromDrive()}
              title="수입신고서·성적서·정밀 실적 폴더·선적서류 수입신고서(품목코드)를 한 번에"
            >
              드라이브에서 가져오기
            </Button>
            {/* 가끔 쓰는 것은 접어 둔다(12/04 버튼 정리) */}
            <details style={{ position: "relative" }}>
              {/* 글자가 아니라 버튼처럼 보이게(12/05 LSY: '더보기'가 설명 글자 같음) */}
              <summary
                style={{
                  cursor: "pointer",
                  listStyle: "none",
                  fontSize: 13,
                  padding: "6px 12px",
                  border: `1px solid ${colors.border}`,
                  borderRadius: 8,
                  background: colors.bg,
                  whiteSpace: "nowrap",
                }}
              >
                다른 가져오기 ▾
              </summary>
              <div
                style={{
                  position: "absolute",
                  right: 0,
                  zIndex: 5,
                  display: "flex",
                  flexDirection: "column",
                  gap: 4,
                  background: "#fff",
                  padding: 6,
                  borderRadius: 8,
                  boxShadow: "0 4px 12px rgba(0,0,0,.12)",
                  whiteSpace: "nowrap",
                }}
              >
                <Button
                  disabled={!shipperId || driveBusy}
                  onClick={() => fromDrive(true)}
                >
                  처음부터 다시 가져오기
                </Button>
                <Button disabled={!shipperId || driveBusy} onClick={fromRounds}>
                  유니패스로 같이 신고된 모델 연결
                </Button>
              </div>
            </details>
            <Button
              variant="primary"
              disabled={!shipperId}
              onClick={() => setUpload(true)}
            >
              {REGISTRY.upload}
            </Button>
          </>
        }
      />
      {driveMsg && (
        <p style={{ margin: `0 0 ${space.sm}px`, fontSize: 13 }}>{driveMsg}</p>
      )}
      {shipMsg && (
        <p style={{ margin: `0 0 ${space.sm}px`, fontSize: 13 }}>{shipMsg}</p>
      )}
      <StatGrid>
        <StatCard
          label={REGISTRY.stats.all}
          value={all?.length ?? null}
          tone="info"
        />
        <StatCard
          label={REGISTRY.stats.valid}
          value={count("유효")}
          tone="ok"
        />
        <StatCard
          label={REGISTRY.stats.soon}
          value={count("만료 임박")}
          tone="warn"
          href="/registry/alerts/"
        />
        <StatCard
          label={REGISTRY.stats.expired}
          value={count("만료")}
          tone="neutral"
        />
      </StatGrid>
      <Card>
        <div
          style={{
            display: "flex",
            gap: space.sm,
            alignItems: "center",
            flexWrap: "wrap",
            marginBottom: space.sm,
          }}
        >
          <RecordFilter
            value={filter}
            onChange={setFilter}
            shown={records?.length ?? 0}
            total={all?.length ?? 0}
            options={all ? recordOptions(all) : undefined}
          />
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
        {records && records.length > 0 && (
          <RecordTable records={records} onChanged={changed} />
        )}
        {shipperId && (
          <DeclOverview shipperId={shipperId} reloadKey={overviewKey} />
        )}
      </Card>

      {upload && (
        <RecordUpload
          shipperId={shipperId}
          shipperName={name}
          onClose={() => setUpload(false)}
          onDone={changed}
        />
      )}
    </div>
  );
}
