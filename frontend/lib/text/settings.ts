// 탭 1. 기업 설정 문구 (DESIGN 7장). 규칙 이름·설명은 백엔드 rules/catalog.json에서 읽는다. 담당: JUJ
export const SETTINGS = {
  // 기업 설정 첫 화면: 작업할 화주 고르기·추가·삭제 (HS 요청 11/25)
  pick: {
    title: "작업할 화주 고르기",
    sub: "먼저 이번에 작업할 화주를 고르세요. 고른 화주는 모든 탭(규칙 설정·서류 등록·판단·검역 리스트)에 똑같이 쓰입니다.",
    subChosen:
      "다른 화주로 작업하려면 카드를 바꿔 누르세요. 새 화주가 생기면 [+ 새 화주 추가]를 누르세요.",
    choose: "고르기",
    selected: "✓ 작업 중",
    rows: (n: number) => `검역이력 ${n}행`,
    add: "새 화주 추가",
    added: (name: string) =>
      `${name}를 추가했습니다. 모든 업무 규칙이 '미설정'입니다. 아래에서 하나씩 정해 저장해 주세요.`,
    pageTitle: "화주 선택·관리",
    pageSub:
      "여기서 고른 화주의 설정이 뒤 단계(서류 등록 → 재질·실적 판단 → 검역 리스트)에 그대로 쓰입니다.",
    remove: "삭제",
    removeTitle: "화주 삭제",
    removeAsk: (name: string) =>
      `${name}를 삭제할까요? 규칙 설정이 삭제됩니다.`,
    removeNote:
      "설정은 백업 폴더(data/deleted_shippers)에 복사해 두므로 필요하면 되살릴 수 있습니다. 이미 만든 검역이력 행은 지우지 않습니다.",
    removing: "삭제 중…",
    removed: (name: string) => `'${name}'을(를) 삭제했습니다.`,
    defaultLocked: "기본 화주는 삭제할 수 없습니다",
    defaultTag: "기본(삭제 불가)",
    rulesLink: "이 화주의 규칙 설정 →",
  },
  // 스위치마다 '무엇이 바뀌나' 한 줄 (로직 점검 반영 11/25). 키 = rules/catalog.json key
  effectLabel: "무엇이 바뀌나:",
  // 실적 구분 기준(기존 규칙 2개를 한 칸으로, 12/04)
  comboEffect: (part: string, text: string) => `${part}을 넣으면 ${text}`,
  comboUnknown: "확인 필요(지금 값이 선택지와 맞지 않음)",
  // 근거 없는 기본값을 두지 않는 고르기 칸(catalog allow_unset, 예: 자료 폴더 검색 기준 12/05)
  unsetFallback: "설정 필요",
  unsetHint: "아직 고르지 않았습니다. 화주 확인 후 골라 저장해 주세요.",
  // 새 화주 '미설정' 시작(12/08): 아직 고르지 않음 ≠ 직접 고른 '사용 안 함'
  pending: {
    badge: "미설정",
    placeholder: "선택해 주세요",
    off: "사용 안 함으로 정하기",
    none: "선택 없음으로 정하기",
    blank: "비워 두기로 정하기",
    empty: "아직 정하지 않았습니다.",
    value: "미설정",
    banner: (n: number) =>
      `아직 정하지 않은 업무 규칙이 ${n}개 있습니다. 모두 정해 저장하기 전에는 이 화주의 서류 처리·판단·신고 묶음·품목사항을 진행하지 않습니다.`,
    bannerList: "정할 항목:",
  },
  // 저장만 되고 실제 동작에는 아직 연결되지 않은 칸(연결 전에는 '적용됨'으로 보이지 않게)
  notLinkedLabel: "연결 전:",
  // 12/09: 모선·제조사 묶음(LSY grouping 연결)·재질 구분 3개·표의 구분 칸이 모두 실제 처리에 연결돼 비었다.
  // 새로 '저장만 되고 처리에 쓰이지 않는' 항목이 생기면 여기에 다시 적는다(화면이 '적용됨'으로 보이지 않게).
  notLinked: {
  } as Record<string, string>,
  effects: {
    folder_search_basis:
      "근거 자료 폴더를 찾을 때 고른 기준의 폴더를 먼저 찾고, 없으면 다른 기준의 폴더를 찾습니다. 설정이 없으면 모델번호 → 실적번호 순서입니다.",
    required_docs:
      "빠진 서류의 칸에 '○○ 자료 추가 필요'가 붙고 행 상태가 '자료 추가 필요'가 됩니다.",
    inbox:
      "켜면 서류 올리기에 [드라이브 접수 폴더에서 가져오기]가 생기고 [새로고침] 때 '{화주}/새 서류/'를 읽습니다. 드라이브 미연결이면 그 이유를 알립니다.",
    merge_spare_parts:
      "부분품 여러 줄이 본품 모델 1행으로 합쳐집니다(행 수가 줄어듦).",
    product_name_with_model:
      "켜면 한글 제품명이 '전기밥솥(RC-100)', 끄면 '전기밥솥'으로 적힙니다(담당자가 고친 값은 그대로).",
    spare_same_as_model: "부분품 행의 재질·실적을 본품 이력에서 가져옵니다.",
    split_record_by_part:
      "한 실적이 재질을 다 덮지 못할 때, 켜면 '본체 실적 / 뚜껑: 부품 실적'으로 나눠 쓰고, 끄면 정밀검사 대상이 됩니다.",
    same_record_same_spec:
      "재질 구분(깊이·용량·용도)이 다른 실적은 고르지 않습니다.",
    color_check:
      "시험성적서 검체 색과 현품 색이 다르면 그 실적을 쓰지 않습니다.",
    material_source_order: "재질 근거를 찾는 순서가 바뀝니다.",
    record_spec_overrides:
      "적어 둔 실적(·모델·재질)의 재질 구분은 이 표의 값을 먼저 씁니다. 공전 기준으로 정해지는 행은 법령 값을 쓰고 이 값은 메모로만 남깁니다(담당자가 고친 값은 그대로).",
    spec_from_test_limits:
      "켜면 다른 근거가 없을 때 성적서 기준 수치(단위)로 재질 구분을 짐작해 '확인 필요'로 두고, 끄면 짐작하지 않습니다.",
    record_spec_match:
      "재질 구분이 같은 실적만: 구분이 다른 실적은 고르지 않습니다. 보지 않음: 구분이 달라도 고를 수 있습니다. 기존 규칙 따름: '같은 실적이면 재질 구분도 같게' 값을 따릅니다.",
    split_row_by_spec_class:
      "켜면 성적서 검체가 재질 구분을 둘 이상 낸 세트 행이 구분마다 한 행으로 나뉩니다(행 수가 늘어남, 담당자가 고친 값·승인 행은 그대로). 끄면 한 행을 유지하고 재질 구분 칸에 확인 표시를 남깁니다.",
    history_diff_column:
      "판단 화면 수정 표의 '같은 신고건 안 차이' 칸에 고른 칸을 보입니다. 기본값이면 자료 폴더 검색 기준(모델번호 → 한글 제품명, 실적번호 → 영문 제품명)을 따르고, 그 기준도 없으면 자동으로 고릅니다.",
    group_by_vessel: "모선이 다른 행은 다른 신고건으로 나뉩니다. 끄면 모선이 달라도 함께 묶일 수 있습니다.",
    group_by_maker: "해외제조업소가 다른 행은 다른 신고건으로 나뉩니다. 끄면 제조업소가 달라도 함께 묶일 수 있습니다.",
    group_by_material: "재질이 다른 행은 다른 신고건으로 나뉩니다.",
    group_by_color:
      "색상이 다른 행은 다른 신고건으로 나뉩니다(어느 색을 볼지는 '색상 기준').",
    color_basis:
      "색상으로 나눌 때 내색만, 외색만, 또는 둘 다(전체)를 봅니다. '색상이 같아야 같은 신고'가 켜져 있어야 효과가 있습니다.",
    one_record_per_declaration:
      "한 신고건에 실적번호가 여러 개면 경고를 붙입니다.",
    max_rows_per_declaration:
      "신고건이 이 행 수에서 끊겨 여러 건으로 나뉩니다.",
    sort_by:
      "신고건 안 행 순서와 신고건 순서가 고른 기준(앞이 우선)으로 바뀝니다. 최대 행 수와 함께 쓰면 신고건 구성도 달라집니다.",
    prefer_past_factory_code:
      "회사명이 같으면 주소가 달라도 예전 신고의 해외제조업소 코드를 씁니다.",
  } as Record<string, string>,
  docOrder: "서류 순서",
  addSort: "+ 기준 추가",
  removeSort: "빼기",
  title: "규칙 설정",
  sub: "화주별로 공통 규칙과 선택 규칙을 켜고 끕니다. 저장 전에 [시험 실행]으로 결과를 미리 봅니다.",
  shippersTitle: "화주 관리",
  shippersSub:
    "화주 목록을 보고 새 화주를 추가합니다. 화주를 누르면 그 화주의 규칙 설정으로 갑니다.",
  list: "화주 목록",
  add: "＋ 화주 추가",
  emptyList: "화주를 추가하세요",
  dryRun: "시험 실행",
  running: "시험 실행 중…",
  save: "저장",
  // 규칙 버전 기준 확정(12/03): 새 규칙은 저장 뒤 새로 만드는 행부터. 기존 행·신고건은 그대로(재계산 안 함)
  saved: (ruleChanged: boolean) =>
    ruleChanged
      ? "저장했습니다. 새 규칙은 지금부터 새로 만드는 행에 적용됩니다(기존 행·신고건은 그대로 둡니다)."
      : "저장했습니다. 규칙은 바뀌지 않았습니다.",
  unsaved: "저장하지 않은 변경이 있습니다",
  // 저장 뒤 규칙 버전 기록 안내(AGENTS 5-6). 실패·보관 이유 문구는 서버 message를 그대로 붙인다(화주명·키 없음)
  ruleVersion: {
    // label = 버전 보기·검역이력 엑셀 파일 이름과 같은 버전 이름(회의 결정 12/05)
    saved: (label: string | null | undefined) =>
      label ? `규칙 버전 '${label}'을(를) 기록했습니다.` : "규칙 버전을 기록했습니다.",
    queued: (reason: string) => `보관함: ${reason}`,
    held: (reason: string, label?: string | null) =>
      label ? `PC 보관('${label}'): ${reason}` : `PC 보관: ${reason}`,
    other: (reason: string) => `규칙 버전 기록: ${reason}`,
    // 12/09: 규칙은 기록했지만 미설정 때문에 검역이력 결과물은 못 남김(자세한 이유·정할 항목은 서버 안내에)
    resultMissing: "확인 필요: 이번 규칙 버전에는 결과물(검역이력·품목사항)이 기록되지 않았습니다.",
  },
  leaveConfirm: "저장하지 않은 변경이 있습니다. 화면을 떠날까요?",
  fixed: "고정",
  exception: "화주 요청 예외",
  proposal: "(제안)",
  advanced: "고급 설정",
  differs: "공통과 다름",
  reasonPrompt: (label: string) =>
    `'${label}'은(는) 화주 요청 예외입니다. 켜는 이유를 적어 주세요.`,
  reasonDefault: "화주 요청에 따른 예외",
  noLimit: "제한 없음",
  driveFolder: "드라이브 접수 폴더",
  // 왼쪽 사이드바 '화주관리' 버튼과 팝업(피드백 12/02)
  manager: {
    button: "화주관리",
    title: "화주관리 — 화주 선택·추가·삭제와 규칙 설정",
  },
  // 왼쪽 사이드바 화주 세로 목록(12/03): 이름 = 작업 화주 바꾸기, ⚙ = 그 화주 설정 팝업(작업 화주는 그대로)
  // 기업 설정 '자료 폴더 정리'(12/10 HS 1순위): PC에서 고른 참고자료 사본을 저장된 검색 기준 자리에 둔다
  // 접수 › [드라이브에서 서류 가져오기](12/11): 연결된 화주 폴더 › 선적서류 안 접수 폴더를 골라 검역 리스트로 가져온다.
  // 가져오기·행 생성·처리완료 이동은 검역 리스트의 드라이브 가져오기(reader /drive/shipments·/drive/import)를 그대로 쓴다
  driveImport: {
    button: "드라이브에서 서류 가져오기",
    title: (label: string) => `드라이브에서 서류 가져오기 — ${label}`,
    scope: (label: string) => `'${label}' 폴더 › 선적서류 안의 접수 폴더(폴더 1개 = 선적 1건)만 보입니다. 다른 화주 폴더는 보이지 않습니다.`,
    moveNotice:
      "가져오기에 성공한 폴더는 검역 리스트에 행을 만든 뒤 화주 폴더의 '처리완료'로 옮겨집니다. 이미 가져온 파일은 다시 가져오지 않습니다. 실패한 폴더는 그대로 남습니다.",
    loading: "선적서류 폴더 목록을 불러오는 중…",
    empty: "선적서류 안에 가져올 접수 폴더가 없습니다.",
    noShipDir:
      "연결된 화주 폴더 안에서 '선적서류' 폴더를 찾지 못해 가져올 수 없습니다. 드라이브에 '선적서류' 폴더를 만든 뒤 다시 여세요.",
    notReady: {
      loading: "드라이브 폴더 연결을 확인하는 중입니다. 잠시 뒤 다시 누르세요.",
      none: "이 화주의 드라이브 폴더가 연결되지 않아 가져올 수 없습니다. [다시 불러오기]로 연결을 확인하세요.",
      not_found: "드라이브 접수 폴더 아래에 이 화주 폴더가 없어 가져올 수 없습니다.",
      ambiguous: "같은 이름의 화주 폴더가 여러 개라 연결되지 않아 가져올 수 없습니다.",
      taken: "맞는 폴더가 다른 화주에 연결되어 있어 가져올 수 없습니다.",
      confirm_needed: "기존 자료가 든 폴더라 아직 연결하지 않았습니다. 사용 여부를 확인해 연결한 뒤 가져오세요.",
      unsaved: "저장하지 않은 설정이 있습니다. 저장한 뒤 가져오세요.",
    } as Record<string, string>,
    reload: "목록 새로 보기",
    pickAll: (n: number) => `가져오지 않은 폴더 모두 고르기(최대 ${n}개)`,
    clear: "선택 지우기",
    max: (n: number) => `한 번에 ${n}개까지 가져올 수 있습니다.`,
    picked: (folders: number, files: number) => `고른 폴더 ${folders}개 · 파일 ${files}개`,
    files: (n: number) => `파일 ${n}개`,
    imported: "가져옴",
    partly: (done: number, all: number) => `일부 가져옴 ${done}/${all}`,
    next: (n: number) => `고른 ${n}건 확인`,
    confirmTitle: "가져오기 전에 확인하세요",
    confirmBody: (folders: number, files: number) => `폴더 ${folders}개(파일 ${files}개)를 검역 리스트로 가져옵니다.`,
    run: "가져오기 실행",
    back: "다시 고르기",
    running: "가져오는 중… (창을 닫지 마세요)",
    close: "닫기",
    done: (ok: number, skipped: number, failed: number) => `가져오기 결과: 성공 ${ok}건 · 건너뜀 ${skipped}건 · 실패 ${failed}건`,
    status: { imported: "가져옴", added: "추가", skipped: "건너뜀(이미 가져온 파일)", failed: "실패" } as Record<string, string>,
    rows: (bl: string, rows: number) => `B/L ${bl || "-"} · 행 ${rows}개`,
    archived: {
      moved: "처리완료로 옮김",
      already: "이미 처리완료에 있음",
    } as Record<string, string>,
    notMoved: "처리완료로 옮기지 않음",
    listRefreshed: "접수 목록을 새로 받았습니다.",
    listRefreshFailed: "접수 목록을 새로 받지 못했습니다. [다시 불러오기]를 눌러 주세요.",
    // 왜 목록이 비었는지(12/11): 접수 영역이 이미 읽은 화주 폴더 목록(depth·done)으로 구분. 드라이브를 다시 읽지 않음
    why: {
      shipDirEmpty: "선적서류 폴더가 비어 있습니다(접수 폴더 0개).",
      doneOnly: (n: number) => `처리완료에 이미 처리한 폴더 ${n}개가 있습니다. 처리완료 폴더는 새 접수로 다시 가져오지 않습니다.`,
      looseFiles: (n: number) => `선적서류 바로 아래 파일 ${n}개는 폴더 밖에 있어 보이지 않습니다. 건별 폴더(폴더 1개 = 선적 1건)에 넣어 주세요.`,
      noDocs: (n: number) => `폴더 ${n}개에 가져올 수 있는 서류(PDF·엑셀·구글 시트·이미지)가 없습니다.`,
      allImported: "보이는 폴더는 모두 이미 가져왔습니다. 다시 가져와도 건너뜁니다.",
      mismatch:
        "화주 폴더 목록에는 서류가 든 폴더가 있는데 가져오기 목록에는 없습니다. [목록 새로 보기]와 접수 영역의 [다시 불러오기]를 눌러 보세요.",
      hidden: "화주명 목록이 없어 폴더 이름을 볼 수 없어 이유를 자세히 알 수 없습니다.",
      truncated: "화주 폴더 항목이 많아 일부만 확인했습니다. 이유가 정확하지 않을 수 있습니다.",
    },
    // [서류 다운로드 받기](12/11): 파일 옆 작은 체크 = PC로 받을 파일(가져올 폴더 선택과 따로)
    pickHelp: "왼쪽 체크 = 가져올 폴더 · ▸를 눌러 펼친 뒤 파일 옆 작은 체크 = PC로 받을 파일(가져오기와 따로)",
    expand: "파일 보기",
    collapse: "파일 접기",
    dlPick: (name: string) => `${name} 다운로드 선택`,
    dlFolderAll: "이 폴더 파일 모두",
    dlButton: (n: number) => (n ? `서류 다운로드 받기 (${n})` : "서류 다운로드 받기"),
    dlNone: "받을 파일을 펼친 목록에서 체크하세요.",
    dlPicked: (n: number) => `다운로드할 파일 ${n}개 (PC 저장만: 행 생성·가져옴 표시·드라이브 이동 없음)`,
    dlZipNote: "여러 파일은 폴더 경로를 그대로 둔 ZIP 1개로 받습니다.",
    dlFetching: (n: number) => `드라이브에서 파일 ${n}개를 받는 중…`,
    dlSaving: "PC로 저장하는 중…",
    dlDone: (ok: number, failed: number, name: string) =>
      `다운로드 완료: ${ok}개 저장${failed ? ` · 받지 못함 ${failed}개` : ""} → ${name}`,
    dlNothing: (failed: number) => `받은 파일이 없습니다(받지 못함 ${failed}개).`,
    dlFailedTitle: "받지 못한 파일",
    dlMax: (n: number) => `한 번에 ${n}개까지 받을 수 있습니다.`,
    errors: {
      login: "로그인이 만료되었습니다. 다시 로그인한 뒤 시도하세요.",
      google: "구글 로그인이 필요하거나 만료되었습니다. 연결 설정에서 구글 로그인을 확인하세요.",
      permission: "드라이브 권한이 없어 읽거나 옮길 수 없습니다. 폴더 공유 권한을 확인하세요.",
      drive: "드라이브에 연결하지 못했습니다.",
      network: "서버와 통신하지 못했습니다. 백엔드가 켜져 있는지 확인한 뒤 다시 시도하세요.",
    },
  },
  referenceUpload: {
    // 단순 사본 저장(12/11 HS): 사용자가 고른 목적지 하나에 고른 파일·폴더 전체를 그대로 복사(자동 분류·실적 검사 없음)
    copy: {
      legend: "자료 폴더 정리 — 고른 목적지에 사본 저장",
      scope:
        "PC에서 고른 파일·폴더의 사본을 연결된 화주 폴더 안 목적지에 그대로 둡니다(PC 원본은 그대로). 폴더는 이름과 하위 폴더 구조를 유지하고, 낱개 파일은 목적지 바로 아래에 둡니다.",
      noJudge:
        "파일 내용으로 위치를 바꾸거나 B/L·모델·실적번호·승인일·다른 화주 실적을 이유로 막지 않습니다. 가져오기·판단·실적 등록·처리완료 이동도 하지 않습니다. 결과물·처리완료 폴더에는 두지 않습니다.",
      destTitle: "사본을 둘 목적지(하나만)",
      destProduct: "현품사진 및 한글표시 사항",
      destShipping: "선적서류",
      destNeeded: "목적지를 먼저 고르세요. 고른 목적지가 지금 고른 모든 파일·폴더에 똑같이 적용됩니다.",
      destChanged: "목적지가 바뀌었습니다. 배치 경로를 다시 미리보기하세요.",
      hashing: "파일 내용 확인 중…",
      head: (path: string, n: number) => `목적지: ${path} · 파일 ${n}개`,
      counts: (planned: number, already: number, conflict: number) =>
        `새로 올림 ${planned}개 · 이미 있음(같은 내용) ${already}개 · 충돌 ${conflict}개`,
      state: { selected: "미리보기 전", planned: "새로 올림", already: "이미 있음(같은 내용, 다시 올리지 않음)", conflict: "충돌", bad_name: "이름 문제" } as Record<string, string>,
      conflictNote: "같은 이름의 다른 파일이 있어 덮어쓰지 않습니다. 이름을 바꾸거나 Drive에서 확인한 뒤 다시 고르세요.",
      resultConflicts: (n: number) => ` / 충돌(두지 않음) ${n}개`,
    },
    open: "자료 폴더 정리",
    close: "자료 폴더 정리 닫기",
    legend: "자료 폴더 정리 — 참고자료·선적서류 사본 배치",
    scope:
      "PC에서 고른 파일만 사본으로 둡니다(PC 원본은 그대로). 드라이브에 직접 올려 둔 파일은 찾거나 옮기지 않습니다.",
    shipping:
      "선적서류(CI·PL·B/L·원산지증명서·입고리스트)도 같이 고를 수 있습니다. 파일 내용과 등록된 선적 건으로 서류 종류·B/L을 확인해(파일·폴더 이름만으로 정하지 않음) '화주 폴더 / 선적서류 / B/L 폴더'에 둡니다. 같은 B/L 폴더가 있으면 그 폴더를 쓰고, 후보가 여러 개면 고르지 않습니다. B/L을 찾지 못하거나 후보가 여러 개면 그 파일(폴더 선택은 그 폴더 묶음)만 보류하니 B/L을 고르거나 입력하세요. 결과물·처리완료 폴더로는 보내지 않습니다(처리완료 이동은 검역 리스트의 완료 조건대로).",
    byModel:
      "모델번호 기준: 여러 모델·실적의 파일을 한꺼번에 고르세요. 파일마다 모델 폴더에 나눠 두고, 시험성적서는 그 모델의 '정밀실적 {실적번호} (승인일)' 폴더에 둡니다(모델이 여럿이면 모델마다 사본).",
    byRecord:
      "실적번호 기준: 여러 실적의 수입신고서·시험성적서 JSON과 제품 PDF·PNG·JPG·XLSX를 한꺼번에 고르세요. 파일마다 실적 폴더에 나눠 둡니다.",
    unclear:
      "[폴더 선택]으로 고른 폴더도 파일 내용·등록 정보로 현품사진 쪽(제품 사진·라벨·제품 엑셀·등록용 수입신고서/시험성적서)과 선적서류(CI·PL·B/L·C/O·입고리스트)를 나눕니다. 둘 다 근거가 없거나 섞였으면 그 파일·묶음만 [지정]에서 배치 위치를 고르세요. 근거(JSON 내용·파일 이름·등록 정보)가 없거나 서로 다르면 그 파일만 '담당자 확인 필요'로 둡니다. 원본 서류에서 확인한 모델·실적번호를 지정하세요. 승인일은 원본 JSON(시험성적서 approval_date·수입신고서 accepted_date)에서만 읽고, 없거나 서로 다르면 그 파일만 '승인일 확인 필요'로 저장에서 뺍니다.",
    files: "파일 선택",
    folders: "폴더 선택",
    foldersHint: "B/L 폴더째(하위 폴더 포함) 고르면 폴더 구조 그대로 둡니다. 여러 B/L 폴더가 든 상위 폴더도 고를 수 있습니다.",
    noBasis:
      "자료 폴더 검색 기준이 아직 없어 참고자료(모델·실적 자료)는 둘 수 없습니다. 선적서류만 고르거나, 기준을 저장한 뒤 참고자료를 고르세요.",
    shippingHead: (shipper: string, bl: string, n: number, path: string) =>
      `[선적서류] 화주 ${shipper} · B/L ${bl} · 파일 ${n}개 → ${path}`,
    bundleLabel: (folder: string, n: number) => `폴더 ${folder}/ (파일 ${n}개)`,
    bundleFiles: "폴더 안 파일",
    steps: "① 파일 선택 → ② 내용 확인·자동 분류 → ③ 배치 경로 미리보기 → ④ 필요한 항목 지정 → ⑤ 사본 저장",
    inspecting: "파일 내용 확인 중…",
    inspectFailed: "파일 내용 확인 실패",
    classifying: "자동 분류 중…",
    preview: "배치 경로 미리보기",
    previewing: "Drive에서 배치 경로 확인 중…",
    save: (files: number, jobs: number) => `사본 저장 (파일 ${files}개 · 배치 작업 ${jobs}개)`,
    failed: "참고자료를 배치하지 못했습니다.",
    classifyFailed: "자동 분류 실패",
    previewFailed: "배치 경로 미리보기 실패",
    saveFailed: "사본 저장 실패",
    serverMismatch:
      "(백엔드 서버가 이 화면보다 옛 버전일 수 있습니다. 백엔드 서버를 다시 켠 뒤 파일을 다시 고르세요.)",
    selected: (n: number) => `선택한 파일 ${n}개`,
    docsDir: "현품사진 및 한글표시 사항",
    placeAt: (folder: string) => `배치 위치: ${folder}`,
    newFolder: "새 폴더",
    shippingGroup: "선적서류",
    referenceGroup: "참고자료",
    pickBlTitle: "B/L 지정(원본 서류에서 확인한 번호)",
    pickBlSelect: "후보에서 고르기",
    pickBlNone: "고르지 않음",
    pickBl: "B/L 번호 입력",
    more: "자세히",
    hide: "접기",
    pick: "지정",
    moreReasons: (n: number) => `외 ${n}건`,
    clear: "전체 비우기",
    remove: "빼기",
    duplicate: (n: number) => `이미 고른 파일 ${n}개는 다시 넣지 않았습니다.`,
    sameName: (names: string) =>
      `같은 이름의 다른 파일은 함께 고를 수 없어 넣지 않았습니다(이름을 바꿔 다시 고르세요): ${names}`,
    stale: "파일이나 지정 값이 바뀌었습니다. 배치 경로를 다시 미리보기하세요.",
    status: {
      selected: "분류 전",
      planned: "배치 예정",
      need_check: "담당자 확인 필요",
      saved: "새로 업로드",
      already: "이미 배치됨",
      failed: "실패",
      skipped: "미처리",
    } as Record<string, string>,
    auto: "자동 분류",
    evidence: "근거",
    targets: "목적지",
    copyName: (name: string) => `사본 이름: ${name}`,
    pickTitle: "지정(원본 서류에서 확인한 값)",
    pickModels: "모델(여러 개면 쉼표)",
    pickRecord: "실적번호",
    pickClear: "지정 지우기",
    // 배치 위치 직접 지정(12/11): 이 파일(폴더 선택은 이 묶음)에만. 필수 정보·소유권·동명 검사는 그대로
    placeTitle: "배치 위치(이 파일·묶음에만)",
    placeProduct: "현품사진 및 한글표시 사항",
    placeShipping: "선적서류",
    placeAutoHint: "하나만 고를 수 있습니다. 체크하지 않으면 파일 내용·등록 정보로 자동 분류합니다.",
    placeApplied: "직접 지정한 위치로 배치 예정 — [배치 경로 미리보기]로 경로를 확인하세요",
    placeStill: (why: string) => `위치를 골라도 아직 저장할 수 없음: ${why}`,
    // 다른 화주 실적번호(12/11): 개발·프로토타입 모드에서만 담당자 확인 후 경고로(운영 모드는 막음, 실적 소속·등록 자료는 그대로)
    ownerOk: "배치 위치·모델·실적번호를 확인함 — 다른 화주에 등록된 실적이지만 지금 화주 폴더에 사본만 저장(개발·프로토타입 모드)",
    ownerWarned: "⚠ 다른 화주 실적(경고)",
    ownerApplied: "확인함 — 경고로 두고 배치 예정. [배치 경로 미리보기]로 경로를 확인하세요",
    placeNeedBasis: "자료 폴더 검색 기준이 저장되지 않아 현품사진 쪽에는 둘 수 없습니다. 기준을 먼저 저장하세요.",
    placeConflict: "원본 내용과 지정이 다릅니다. 원본을 확인했다면 체크하세요.",
    placeForce: "원본 내용과 달라도 이 위치에 둠(담당자 재확인)",
    placeShort: { product: "현품사진 및 한글표시 사항", shipping: "선적서류", unknown: "확인 필요" } as Record<string, string>,
    placeBy: { auto: "자동 분류", manual: "직접 지정" } as Record<string, string>,
    placeLine: (where: string, by: string, why: string) => `최종 위치: ${where} (${by}${why ? ` — ${why}` : ""})`,
    sending: "파일을 서버로 보내는 중…",
    progress: (total: number, done: number) => `총 ${total}개 작업 중 ${done}개 처리`,
    resultJobs: (saved: number, already: number, failed: number, skipped: number) =>
      `이번 저장(배치 작업): 새로 업로드 ${saved}개 / 이미 배치됨 ${already}개 / 실패 ${failed}개 / 미처리 ${skipped}개`,
    resultFiles: (saved: number, already: number, failed: number, skipped: number, need: number) =>
      `파일 기준: 새로 업로드 ${saved}개 / 이미 배치됨 ${already}개 / 실패 ${failed}개 / 미처리 ${skipped}개 / 확인 필요(보내지 않음) ${need}개`,
    retry: "실패·미처리 파일만 다시 미리보기",
    fileList: "선택한 파일 목록",
    nothingToSend: "보낼 파일이 없습니다(확인 필요 파일은 지정한 뒤 다시 미리보기하세요).",
    excluded: (n: number) =>
      `확인 필요 파일 ${n}개는 저장 대상에서 뺐습니다([지정]에서 B/L·모델·실적번호를 넣고 다시 미리보기하세요. 승인일 확인 필요 파일은 원본 JSON의 날짜를 확인한 뒤 다시 고르세요).`,
  },
  sidebar: {
    title: "화주",
    current: "작업 중",
    none: "작업 화주를 고르세요",
    empty: "등록된 화주가 없습니다.",
    loadError: "화주 목록을 불러오지 못했습니다.",
    pickTitle: (name: string) => `${name}을(를) 작업 화주로`,
    settings: "⚙ 화주설정",
    settingsAria: (name: string) => `${name} 화주설정 열기`,
    settingsTitle: (name: string) => `${name} — 화주설정`,
    add: "＋ 화주 추가",
    // 화주설정 창 상단 화주명 옆 버튼 = 그 화주에 연결된 드라이브 폴더를 새 탭으로(12/10, 예전 사이드바 📁). 주소(폴더 ID)는 화면에 보이지 않는다
    drive: "구글 드라이브로 이동하기",
    driveAria: (name: string) => `${name} 드라이브 폴더 새 탭으로 열기`,
    driveOpening: "폴더 주소 확인 중…",
    driveErrors: {
      folder_not_linked: "드라이브 폴더가 아직 연결되지 않았습니다. ⚙ 화주설정을 열면 폴더를 찾아 연결합니다.",
      folder_unavailable:
        "연결된 폴더를 열 수 없습니다(지워졌거나 이름이 바뀌었거나 권한이 없음). ⚙ 화주설정에서 [다시 불러오기]를 눌러 주세요.",
      google_login_required: "구글 로그인이 필요합니다. 연결 상태에서 구글 로그인을 확인하세요.",
      folder_not_configured: "드라이브 접수 폴더가 설정되지 않아 열 수 없습니다.",
      google_error: "드라이브에서 폴더를 확인하지 못했습니다. 잠시 후 다시 눌러 주세요.",
      network: "서버에 연결하지 못해 폴더를 열 수 없습니다.",
    } as Record<string, string>,
    driveErrorDefault: "폴더 열기 주소를 받지 못했습니다. ⚙ 화주설정에서 [다시 불러오기]를 눌러 주세요.",
    drivePopupBlocked: "브라우저가 새 탭을 막았습니다. 팝업 허용 후 다시 눌러 주세요.",
  },
  // 화주를 고르면 자기 가명 폴더(예: A기업)를 자동으로 찾아 연결·표시(12/02). 고르기·연결 버튼 없음, 폴더 ID는 서버에만
  // 화주 메모·특이사항(서술형 참고 메모, 12/07). 설정 키 shipper_notes 하나만 쓴다
  notes: {
    title: "화주 메모·특이사항",
    reference: "참고용 · 규칙 설정과 별개",
    edit: "메모 수정",
    done: "수정 마침",
    empty: "적어 둔 메모가 없습니다. [메모 수정]을 눌러 이 화주의 특이사항을 적어 주세요.",
    placeholder:
      "이 화주의 업무 특이사항을 자유롭게 여러 줄로 적어 주세요.\n예)\n- 화주 특징: …\n- 부분품: …\n- 공장 코드: …\n\n실제 화주명은 적지 마세요.",
    // 화면 배치 스위치 color_skip_on_top(A사, 12/08)일 때: '화주 특이사항' 카드 = ① 화주 특징 + ② 색상 비교
    cardTitle: "화주 특이사항",
    memoTitle: "① 화주 특징",
    cardReference: "서술형 참고 메모 · 규칙 설정과 별개",
    cardEmpty: "적어 둔 메모가 없습니다. [메모 수정]을 눌러 이 화주의 특징을 적어 주세요.",
    cardPlaceholder:
      "이 화주의 특징을 자유롭게 여러 줄로 적어 주세요.\n예)\n- OEM 제품 위주, 정밀검사 실적 관리 중심\n- 부분품: …\n- 공장 코드: …\n\n실제 화주명은 적지 마세요.",
    hint: "화주마다 따로 저장되는 참고용 메모입니다. 규칙이 아니라서 판단 결과를 바꾸지 않고, 메모만 고쳐도 새 규칙 버전이 생기지 않습니다. 위 [저장]을 눌러야 저장됩니다.",
    max: 4000,
    count: (n: number) => `${n.toLocaleString()} / 4,000자`,
    summary: (v: unknown) => {
      const t = typeof v === "string" ? v.trim() : "";
      if (!t) return "(비어 있음)";
      const lines = t.split("\n").length;
      const one = t.replace(/\s+/g, " ");
      return `${one.length > 40 ? `${one.slice(0, 40)}…` : one} (${lines}줄, ${t.length}자)`;
    },
  },
  // 화주 특이사항 ② 색상 비교(12/08): 기존 color_check를 뒤집어 보인다(체크 = color_check false). 새 키 없음
  colorSkip: {
    title: "② 색상 비교",
    label: "시험성적서 색상 비교를 하지 않음",
    description: "체크하면 시험성적서 색상과 현품 색상을 비교하지 않습니다.",
    separate: "신고 묶음의 '색상이 같아야 같은 신고'와는 별개입니다. 규칙이라 저장하면 새 규칙 버전이 기록됩니다.",
    comboNote: "이 화주는 색상 비교를 맨 위 '화주 특이사항 › ② 색상 비교'에서 정합니다.",
    checked: "체크함(비교 안 함)",
    unchecked: "체크 안 함(비교함)",
  },
  // 자료 폴더 검색 기준 [검색 확인](12/07): 성공 문구는 실제 검색 응답(ok)일 때만
  // 12/09: 실패하면 "검색 확인 실패: <이유>" — 이유는 응답 status로만 고른다(서버 메시지·폴더 ID는 보이지 않음)
  folderCheck: {
    button: "검색 확인",
    running: "검색 중…",
    done: "자료 폴더 검색이 완료되었습니다.",
    saveFirst: "저장하지 않은 변경이 있습니다. 저장한 뒤 확인하세요.",
    fail: "검색 확인 실패",
    reasons: {
      basis_not_set: () => "자료 폴더 검색 기준이 아직 정해지지 않았습니다. 기준을 고르고 저장한 뒤 확인하세요.",
      folder_not_configured: () => "드라이브 접수 폴더가 설정되지 않았습니다.",
      login_required: () => "구글 로그인이 필요합니다. 연결 설정에서 구글 로그인을 확인하세요.",
      permission_denied: () => "드라이브 폴더를 읽을 권한이 없습니다. 이 계정에 폴더 보기 권한이 있는지 확인하세요.",
      drive_error: () => "드라이브와 통신하지 못했습니다. 잠시 후 다시 확인하세요.",
      busy: () => "다른 작업이 진행 중입니다. 잠시 후 다시 확인하세요.",
      shipper_folder_missing: (d: { candidates: string | null }) =>
        `접수 폴더 아래에 화주 폴더(${[...new Set((d.candidates ?? "").split("·"))].filter(Boolean).join("·")})가 없습니다.`,
      shipper_folder_ambiguous: (d: { label: string | null }) =>
        `'${d.label ?? ""}' 이름의 화주 폴더가 여러 개라 고르지 않았습니다. 하나만 남겨 주세요.`,
      shipper_folder_taken: (d: { label: string | null }) =>
        `'${d.label ?? ""}' 폴더는 다른 화주에 연결되어 있어 쓰지 않았습니다.`,
      shipper_folder_unconfirmed: (d: { label: string | null }) =>
        `'${d.label ?? ""}' 폴더에 기존 자료가 있어 아직 연결하지 않았습니다. 위 드라이브 접수 폴더에서 [이 폴더 연결]로 확인해 주세요.`,
      docs_folder_missing: (d: { label: string | null }) =>
        `'${d.label ?? ""}' 폴더 안에 '현품사진 및 한글표시 사항' 폴더가 없습니다.`,
      no_sample_folder: (d: { basis: "model" | "record" | null }) =>
        `자료 폴더 안에 ${d.basis === "record" ? "실적번호" : "모델번호"} 이름의 폴더가 없습니다.`,
      search_folder_differs: (d: { label: string | null }) =>
        `자료 검색이 연결된 '${d.label ?? ""}' 폴더가 아닌 다른 폴더를 찾았거나 찾지 못했습니다.`,
      not_found: (d: { basis: "model" | "record" | null }) =>
        `연결된 폴더의 ${d.basis === "record" ? "실적번호" : "모델번호"} 폴더를 자료 검색이 찾지 못했습니다.`,
      mismatch: () => "저장된 기준과 다른 기준으로 자료를 찾았습니다.",
    } as Record<
      string,
      (d: { label: string | null; candidates: string | null; basis: "model" | "record" | null }) => string
    >,
    network: "서버에 연결하지 못했습니다.",
  },
  drive: {
    loading: "접수 폴더를 찾는 중…",
    connected: (label: string) => `${label} 폴더에 연결되어 있습니다.`,
    // 찾은 이름 목록(예: 'C사·C기업·C')은 화면 표기 규칙으로 'C기업'이 'C사'로 바뀌어 오므로 겹친 이름은 한 번만(12/09)
    // 만들 이름은 첫 이름('C사') 하나로 안내: 자료 폴더 검색([검색 확인]·판단)은 'C사' 형식만 찾는다(12/08 팀 결정)
    notFound: (label: string) => {
      const names = [...new Set(label.split("·"))];
      return `접수 폴더 아래에 '${names.join("·")}' 폴더가 없습니다. 드라이브 접수 폴더 바로 아래에 '${names[0]}' 이름으로 폴더를 만든 뒤 [다시 불러오기]를 눌러 주세요(자료 폴더 검색도 '${names[0]}' 폴더에서 찾습니다).`;
    },
    ambiguous: (label: string) =>
      `'${label}' 이름의 폴더가 여러 개라 자동으로 연결하지 않았습니다. 하나만 남겨 주세요.`,
    // 12/11: 화주명 기준 검색 — 다른 화주 폴더는 중복 연결하지 않고, 자료가 든 폴더는 확인 뒤에만 연결
    taken: (label: string) =>
      `'${label}' 폴더는 이미 다른 화주에 연결되어 있어 연결하지 않았습니다. 이 화주용 '${label}' 폴더를 따로 만들거나 화주명을 확인해 주세요.`,
    confirmNeeded: (label: string) =>
      `접수 폴더 아래 '${label}' 폴더에 이미 자료가 있습니다. 이 화주의 폴더가 맞으면 [이 폴더 연결]을 눌러 주세요.`,
    confirmReregistered:
      "같은 화주명으로 등록했다가 삭제한 화주가 있습니다. 예전 화주의 자료가 든 폴더일 수 있습니다.",
    confirmNoInherit: "폴더만 연결하며, 예전 화주의 작업 기록(검역이력·실적·설정)은 이어받지 않습니다. 폴더 안 자료는 옮기거나 지우지 않습니다.",
    confirmButton: "이 폴더 연결",
    confirming: "연결 중…",
    // 신규 화주 기본 폴더(12/09): 준비됨은 서버가 세 폴더를 다시 읽어 확인했을 때만
    baseReady: (created: string[]) =>
      created.length
        ? `기본 폴더를 준비했습니다(새로 만듦: ${created.join(", ")}).`
        : "기본 폴더(선적서류·현품사진 및 한글표시 사항·결과물·처리완료)가 준비되어 있습니다.",
    baseFailed: (reason: string) => `기본 폴더를 준비하지 못했습니다: ${reason}`,
    basePartial: (created: string[]) => (created.length ? ` (이번에 만든 폴더: ${created.join(", ")})` : ""),
    baseReasons: {
      google_login_required: "구글 로그인이 필요합니다.",
      drive_permission_denied: "드라이브에 폴더를 만들 권한이 없습니다.",
      google_error: "드라이브와 통신하지 못했습니다.",
      read_only_drive: "쓰기용 연습 드라이브가 아니어서 만들지 않았습니다.",
      folder_not_linked: "화주 폴더가 아직 연결되지 않았습니다.",
      not_confirmed: "만든 뒤 다시 확인했지만 폴더가 보이지 않습니다.",
      busy: "다른 작업이 진행 중입니다.",
      folder_not_configured: "드라이브 접수 폴더가 설정되지 않았습니다.",
      folder_check_denied: "연결된 폴더를 확인할 권한이 없습니다.",
      unexpected: "예상하지 못한 오류가 났습니다.",
      network: "서버에 연결하지 못했습니다.",
    } as Record<string, string>,
    baseReasonDefault: "알 수 없는 오류",
    // 신규 화주 드라이브 준비(12/11): 등록 때 한 번 + [다시 시도]. 목록을 열 때는 만들지 않는다
    setupFailed: (reason: string) => `화주 등록 완료 / 드라이브 준비 실패: ${reason}`,
    setupPending: (label: string) =>
      `'${label}' 드라이브 폴더가 아직 준비되지 않았습니다. [드라이브 폴더 준비]를 누르면 접수 폴더 아래 '${label}' 폴더와 기본 폴더 4개(선적서류·현품사진 및 한글표시 사항·결과물·처리완료) 중 없는 것만 만들고 연결합니다. 있는 자료는 옮기거나 지우지 않습니다.`,
    setupContinue: "이미 만든 폴더는 다시 쓰고 없는 것만 이어서 만듭니다.",
    setupButton: "드라이브 폴더 준비",
    setupRetry: "다시 시도",
    setupBusy: "준비 중…",
    setupFolderCreated: (label: string) => `'${label}' 폴더를 만들어 연결했습니다.`,
    baseRetry: "기본 폴더 다시 준비",
    baseRetrying: "준비 중…",
    itemsTitle: "폴더 안 항목",
    empty: "폴더가 비어 있습니다.",
    // 목록 분류(12/08): 화주 폴더 바로 아래 폴더 이름 기준, 하위 항목도 같은 분류
    // [폴더 열기](12/09): 연결된 화주 폴더를 새 탭으로. 자료 올리기는 열린 드라이브에서 사용자가 직접
    open: "폴더 열기 ↗",
    openTitle: (label: string) => `${label} 폴더를 드라이브 새 탭으로 엽니다(자료는 열린 드라이브에서 직접 올리세요).`,
    openChecking: "폴더 열기 주소를 확인하는 중…",
    openDisabled: "폴더가 연결되어야 열 수 있습니다.",
    openErrors: {
      folder_not_linked: "이 화주의 폴더가 아직 연결되지 않아 열 수 없습니다. [다시 불러오기]를 눌러 주세요.",
      folder_unavailable:
        "연결된 폴더를 열 수 없습니다(지워졌거나 이름이 바뀌었거나 권한이 없음). [다시 불러오기]를 눌러 주세요.",
      google_login_required: "구글 로그인이 필요해 폴더를 열 수 없습니다. 연결 설정에서 구글 로그인을 확인하세요.",
      google_error: "드라이브에서 폴더를 확인하지 못해 열 수 없습니다. 잠시 후 [다시 불러오기]를 눌러 주세요.",
      network: "서버에 연결하지 못해 폴더를 열 수 없습니다.",
    } as Record<string, string>,
    openErrorDefault: "폴더 열기 주소를 받지 못했습니다. [다시 불러오기]를 눌러 주세요.",
    intakeTitle: "접수 건",
    intakeCount: (fresh: number, done: number) => (done > 0 ? `새 ${fresh} · 처리완료 ${done}` : `${fresh}`),
    intakeEmpty: "접수 건이 없습니다.",
    // 처리완료만 있을 때(12/09): '없습니다'만 보이면 헷갈리므로 처리완료 목록이 있음을 함께 알린다
    intakeOnlyDone: "새 접수 건이 없습니다. 아래는 이미 처리완료된 건입니다.",
    doneBadge: "처리완료",
    doneNote: "처리완료 건은 조회용으로만 보여 주며 다시 처리 대상에 넣지 않습니다.",
    productTitle: "제품 자료",
    productEmpty: "제품 자료가 없습니다.",
    productTopBadge: "상위 폴더",
    excluded: (names: string[]) => `${names.join("·")} 폴더(결과물 저장용)는 접수 목록에 넣지 않습니다.`,
    expand: (name: string) => `${name} 펼치기`,
    collapse: (name: string) => `${name} 접기`,
    childCount: (n: number) => `${n}개`,
    hiddenName: "(이름 숨김)",
    namesHidden:
      "화주명 목록이 없어 실제 화주명을 가릴 수 없으므로 이름은 숨기고 종류만 보입니다. 목록은 서버가 DB에서 자동으로 만들며, 상태는 연결 설정에서 볼 수 있습니다.",
    truncated: (n: number) =>
      `항목이 많아 일부(${n}개)만 보입니다. 화주 폴더 안 3단계까지·하위 폴더 80개까지 조회합니다. 아래 '없습니다' 안내는 조회한 범위 기준입니다.`,
    retry: "다시 불러오기",
    // 목록 캐시(12/09): 처음 한 번 조회한 목록을 이 창에서 기억한다(새로고침하면 다시 조회)
    refreshing: "갱신 중…",
    refreshingNote: "최신 목록을 불러오는 중입니다. 아래는 마지막으로 불러온 목록입니다.",
    fetchedAt: (ms: number) => {
      const d = new Date(ms);
      const p = (n: number) => String(n).padStart(2, "0");
      return `마지막 조회: ${d.getMonth() + 1}/${d.getDate()} ${p(d.getHours())}:${p(d.getMinutes())}:${p(d.getSeconds())}.`;
    },
    cacheHint: "새 자료를 추가했다면 [다시 불러오기]를 눌러 주세요.",
    refreshFailed: (reason: string) =>
      `최신 목록을 불러오지 못했습니다(${reason}). 아래는 마지막으로 불러온 목록입니다. [다시 불러오기]로 다시 시도해 주세요.`,
    retryHint: "[다시 불러오기]로 다시 시도해 주세요.",
    note: "자동 연결이며 목록 조회만 합니다(드라이브 폴더·파일을 만들거나 옮기거나 내려받지 않음). 화주 폴더 안 3단계(건별 폴더 안 서류)까지 보입니다. 폴더명(B/L 번호 등)은 그대로 표시하고, 이름 속 실제 화주명만 가립니다. 폴더 ID는 서버 안에만 저장됩니다.",
    kinds: {
      folder: "폴더",
      pdf: "PDF",
      excel: "엑셀",
      sheet: "구글 시트",
      image: "이미지",
      other: "기타",
    } as Record<string, string>,
    // 오류 코드(백엔드 a4_settings/drive_folders/service.py) → 고정 문구. 서버 메시지는 그대로 보이지 않는다
    errors: {
      google_login_required:
        "구글 로그인이 필요합니다. 연결 설정에서 구글 로그인을 확인하세요.",
      folder_not_configured: "드라이브 접수 폴더가 설정되지 않았습니다.",
      google_error: "드라이브 폴더 목록을 읽지 못했습니다.",
      // 12/09: 저장된 폴더를 확인할 권한이 없음(403). 연결은 지우거나 바꾸지 않는다
      folder_check_denied: "연결된 드라이브 폴더를 확인할 권한이 없습니다. 기존 연결은 그대로 두었습니다.",
      drive_permission_denied: "드라이브 폴더를 읽을 권한이 없습니다. 이 계정에 폴더 보기 권한이 있는지 확인하세요.",
      no_alias: "이 화주의 별칭이 없어 폴더를 찾을 수 없습니다.",
      confirm_changed: "확인한 뒤 폴더가 바뀌었습니다. [다시 불러오기]로 다시 확인해 주세요.",
      not_found: "화주 설정이 없습니다.",
      busy: "다른 작업이 진행 중입니다. 잠시 후 다시 시도해 주세요.",
      network: "서버에 연결하지 못했습니다.",
    } as Record<string, string>,
    errorDefault: "접수 폴더를 불러오지 못했습니다.",
  },
  // 실적별 재질 구분 고정 표(record_spec_overrides, 12/07)
  specOverrides: {
    colRecord: "실적접수번호",
    colModel: "모델명",
    colMaterial: "재질",
    colSpec: "재질 구분",
    colAction: "삭제",
    optional: "(선택)",
    recordPlaceholder: "예: 202300000000",
    allPlaceholder: "비우면 모두",
    pick: "재질 구분 고르기",
    custom: "직접 입력…",
    customPlaceholder: "재질 구분을 직접 적기",
    customAria: "재질 구분 직접 입력",
    savedExcluded: (v: string) => `${v} (기존 값 · 지금 선택지에서 뺀 구분)`,
    empty: "정해 둔 실적이 없습니다. [행 추가]로 실적마다 재질 구분을 정할 수 있습니다.",
    add: "+ 행 추가",
    remove: "삭제",
    removeAria: (n: number) => `${n}번째 줄 삭제`,
    aria: (n: number, col: string) => `${n}번째 줄 ${col}`,
    needRecord: "실적접수번호를 적어 주세요",
    needSpec: "재질 구분을 고르거나 적어 주세요",
    duplicate: "같은 실적·모델명·재질 줄이 있습니다",
    loading: "재질 구분 선택지를 불러오는 중…",
    loadError: "재질 구분 선택지를 불러오지 못했습니다. [직접 입력]으로 적을 수 있습니다.",
    noOptions: "불러온 재질 구분 선택지가 없습니다. [직접 입력]으로 적어 주세요.",
    source: (src: string, n: number) =>
      `선택지 ${n}개${src ? ` · 기준: ${src}` : ""}. 선택지에 마우스를 올리면 공전 원문 구분이 보입니다.`,
    excludedNote: (n: number) => `이 화주는 ${n}개 구분을 선택지에서 뺐습니다(이미 저장된 값은 그대로).`,
    summary: (rows: { record_no: string; spec: string }[]) =>
      rows.length === 0
        ? "(없음)"
        : `${rows.length}줄: ${rows
            .slice(0, 2)
            .map((r) => `${r.record_no} → ${r.spec}`)
            .join(", ")}${rows.length > 2 ? " …" : ""}`,
  },
  // 신고 묶음 중요 조건을 끌 때 확인 팝업(12/07)
  confirmOff: {
    title: "정말 해제하시겠습니까?",
    item: "해제할 항목",
    impact: {
      group_by_vessel: "모선이 다른 품목도 다른 묶음 조건이 같으면 함께 묶일 수 있습니다.",
      group_by_maker: "제조업소가 다른 품목도 다른 묶음 조건이 같으면 함께 묶일 수 있습니다.",
      group_by_material: "재질이 다른 품목도 다른 묶음 조건이 같으면 함께 묶일 수 있습니다.",
      group_by_color: "색상이 다른 품목도 다른 묶음 조건이 같으면 함께 묶일 수 있습니다.",
    } as Record<string, string>,
    note: "[해제]를 눌러도 바로 저장되지 않습니다. 위 [저장]을 눌러 저장 확인 팝업에서 적용해야 반영됩니다.",
    cancel: "취소",
    ok: "해제",
  },
  // 재질 판단 근거 순서: 세로 목록, 손잡이로 끌어 순서 바꾸기(12/08, SourceOrderList). A3 resolve.py: 목록 순서대로, 비우면 기본 순서
  sourceOrder: {
    handle: (name: string, n: number, total: number) => `${name}, ${n}/${total}번째. 위·아래 화살표로 순서 바꾸기`,
    handleTitle: "잡고 위아래로 끌어 순서를 바꿉니다(키보드: ↑·↓)",
    moved: (name: string, n: number, total: number) => `${name}을(를) ${n}/${total}번째로 옮겼습니다.`,
    empty: "저장된 순서가 없어 판단 담당의 기본 순서로 판단합니다.",
    unused: "순서에 없는 자료(재질 판단에 쓰지 않음):",
    add: (name: string) => `+ ${name}`,
    addAria: (name: string) => `${name} 순서 맨 뒤에 넣기`,
    reset: "기본 순서로 돌아가기",
    defaultIs: (names: string) => `이 화주 기본: ${names} · 화면 값만 바뀌고 [저장]해야 적용됩니다.`,
    noDefault: "이 화주의 기본 순서를 불러오지 못했습니다.",
    none: "(없음)",
  },
  orderUpLabel: (name: string) => `${name} 위로`,
  orderDownLabel: (name: string) => `${name} 아래로`,
  // 신규 화주 추가 모달: 통관고유부호 + 화주명 (2차 기업 미팅 12/08: 별칭 → 화주명, 실제 화주명 허용).
  // cancel은 화주 삭제 창(ShipperPicker)도 같이 쓴다
  newShipper: {
    title: "신규 화주 추가",
    code: "사업자 통관고유부호",
    codePlaceholder: "예: TEST000000003",
    codeHelpDev: "개발용 가상 통관고유부호를 입력하세요.",
    codeHelpProd:
      "실제 통관고유부호 형식이 확정되기 전이라 운영 환경에서는 등록할 수 없습니다.",
    name: "화주명",
    namePlaceholder: "예: 주식회사 한국무역",
    required: "*",
    defaultRules:
      "신규 화주는 모든 업무 규칙이 '미설정'으로 시작합니다. 등록 후 바로 열리는 화주설정에서 직접 정해 주세요.",
    checking: "확인 중…",
    codeOk: "사용 가능한 가상 부호입니다.",
    nameOk: "사용 가능한 화주명입니다.",
    // 사유 코드(백엔드 shippers/identity.py·service.py) → 문구
    codeReasons: {
      required: "통관고유부호를 입력해 주세요.",
      format:
        "형식이 맞지 않습니다. 개발 환경에서는 TEST + 숫자 9자리(예: TEST000000003)만 쓸 수 있습니다.",
      // 삭제된 화주의 부호는 막지 않는다(새 화주로 등록, 12/10). 지금 쓰는 화주와 같을 때만
      duplicate: "현재 사용 중인 화주의 통관고유부호입니다.",
      // 12/11: 이 PC에서 지웠지만 팀 공유 화주 목록에는 아직 남은 화주의 부호(공유 목록 삭제 반영 전에는 등록 불가)
      deleted_shared:
        "이 PC에서 삭제한 화주의 통관고유부호인데, 팀 공유 화주 목록에는 아직 남아 있어 새로 등록할 수 없습니다(공유 목록 삭제 반영 필요).",
      prod_test_blocked:
        "운영 환경에서는 가상(TEST) 부호를 등록할 수 없습니다.",
      prod_not_ready:
        "실제 통관고유부호 형식이 확정되기 전이라 운영 환경에서는 등록할 수 없습니다.",
    } as Record<string, string>,
    nameReasons: {
      required: "화주명을 입력해 주세요.",
      too_long: "화주명이 너무 깁니다.",
      format: "화주명에 쓸 수 없는 글자(꺾쇠·제어 문자)가 있습니다.",
      duplicate: "이미 등록된 화주명입니다.",
    } as Record<string, string>,
    create: "추가",
    creating: "추가 중…(드라이브 폴더 준비 포함)",
    cancel: "취소",
    // 등록 뒤 드라이브 준비 결과(12/11). 드라이브가 실패해도 등록은 끝난 것으로 구분해 보인다
    registered: "화주 등록 완료",
    driveFailed: (reason: string) => `드라이브 준비 실패: ${reason}`,
    driveCheck: (label: string) =>
      `드라이브 폴더 확인 필요: 접수 폴더 아래 '${label}' 폴더를 바로 연결하지 않았습니다(기존 자료·같은 이름 여러 개·다른 화주 연결 중 하나).`,
    driveLater:
      "⚙ 화주설정 › 드라이브 접수 폴더에서 안내를 확인하고 [다시 시도]로 이어서 준비할 수 있습니다. 이미 만든 폴더는 다시 만들지 않습니다.",
    ok: "확인",
  },
  // 받는 서류 › 현품사진 아래 사진 설정(화주별 저장, 실제 업로드는 서류 접수 단계). 규칙 이름·설명은 catalog
  photo: {
    title: "현품 사진 설정",
    intro: "이 화주의 사진을 받는 방식과 색상 확인 여부를 정해 주세요.",
    modeHelp: {
      reuse: "같은 품목·모델에 등록한 사진을 다시 활용하는 방식이에요.",
      per_declaration:
        "이번 신고 건에 해당하는 품목 사진을 건마다 받는 방식이에요.",
    } as Record<string, string>,
    productsPlaceholder:
      "예: 도자기 그릇 / 모델 SAMPLE-100\n실리콘 뚜껑 / 모델 SAMPLE-200",
    productsSet: "위 제품은 제품 색상이 보이는 현품 사진을 반드시 받아야 해요.",
    productsNeeded: "대상 제품 확인 필요: 제품명·모델을 입력해 주세요.",
    photoIncluded: "‘받는 서류’에 현품사진이 포함되어 있어요.",
    photoMissing:
      "사진을 필수로 받으려면 위 ‘받는 서류’에서 현품사진을 체크해 주세요.",
    saveHint: "변경 후 화면 위의 ‘저장’을 눌러 주세요.",
  },
  // 저장 확인 팝업(회의 결정 12/05): 변경 내용 확인 → 확인하면 즉시 적용, 버전 날짜는 자동 기록
  confirm: {
    title: "변경한 규칙을 적용할까요?",
    notesTitle: "화주 메모·특이사항을 저장할까요?",
    notesTitleCard: "화주 특징 메모를 저장할까요?",
    notesApplyNote: "메모만 저장합니다. 규칙은 바뀌지 않아 새 규칙 버전이 만들어지지 않습니다.",
    shipper: "선택한 화주",
    colItem: "변경 항목",
    colBefore: "이전",
    colAfter: "변경 후",
    applyNote: "확인하면 새 규칙이 즉시 적용되고, 버전 날짜는 자동 기록됩니다.",
    cancelNote: "취소하면 변경 내용은 저장되지 않습니다.",
    cancel: "취소",
    ok: "확인하고 적용",
    retry: "다시 시도",
    saving: "적용 중…",
    opening: "확인 중…",
    failed: "적용하지 못했습니다. 입력한 변경은 그대로 있으니 다시 시도해 주세요.",
    noRuleChange: "바뀐 규칙이 없습니다. 적용해도 새 규칙 버전은 만들지 않습니다.",
    unconfirmed: (n: number, total: number) =>
      `확정(확인함·승인) 안 된 행이 ${n}개 있습니다(전체 ${total}개). 규칙 버전 기록에는 확정된 행만 들어가고, 나머지는 개수만 남습니다.`,
    unconfirmedUnknown: "확정 안 된 행 수를 확인하지 못했습니다. 규칙 버전 기록에는 확정된 행만 들어갑니다.",
    exceptions: "화주 요청 예외 이유",
    on: "켬",
    off: "끔",
    none: "없음",
    noLimit: "제한 없음",
    docOrder: "서류 순서",
    empty: "(비어 있음)",
  },
  dry: {
    title: (src: string) => `시험 실행 결과 · ${src}`,
    before: "바꾸기 전",
    after: "바꾼 뒤",
    decl: (i: number) => `신고건 ${i}`,
    changed: "바뀐 규칙",
    noChange: "바뀐 규칙 없음 (설정을 바꾼 뒤 시험 실행하세요)",
    switches: "스위치 상태",
    splitRows: (before: number, after: number) => `세트 나눔으로 생긴 행: ${before}개 → ${after}개`,
    on: "켬",
    off: "끔",
    none: "—",
  },
  orderUp: "↑",
  orderDown: "↓",
  // ⑤ 규칙 버전 보기(읽기 전용, AGENTS 5-6). 과거 기록은 현재 설정·검역이력에 쓰지 않는다
  versions: {
    title: "규칙 타임라인",
    sub: "지금 규칙과 결과물, 지난 규칙 기간의 기록을 봅니다. 과거 기록은 읽기 전용이며 지금 작업에 반영되지 않습니다.",
    open: "규칙 타임라인 →",
    backToRules: "← 규칙 설정",
    pickLabel: "보기",
    current: "지금 보기 (적용 중인 규칙)",
    pastBadge: "과거 기록 · 읽기 전용",
    currentBadge: "지금",
    // 버전 이름 = 검역이력 엑셀 파일 이름(회의 결정 12/05). 이름은 백엔드 versions/naming.py 한 곳에서 만든다
    versionOption: (label: string) => label,
    download: "검역이력 엑셀 내려받기",
    downloading: "내려받는 중…",
    downloadName: (f: string) => `파일 이름: ${f}`,
    downloadPast: "이 기록에 보관된 검역이력 결과물로 만듭니다(지금 행이 아님).",
    downloadCurrent: "지금 검역이력 행으로 만듭니다.",
    downloadFailed: "검역이력 엑셀을 내려받지 못했습니다.",
    period: "기간",
    // 시작일 미상 기록(core start_unknown, 12/05부터 기본 화주도 Supabase에 올라감)은 valid_from이 비어 있다
    periodValue: (from: string | null, to: string | null) =>
      `${from ?? "시작일 미상"} ~ ${to ?? "(마지막 날 미입력)"}`,
    currentSince: (since: string | null) =>
      since
        ? `${since}부터 적용 중(설정 저장 시각)`
        : "시작일 미상(버전 기록 전부터 쓰던 규칙)",
    recordedAt: "기록 시각",
    fixEnd: "마지막 날 고치기",
    fixEndSave: "수정 줄 추가",
    fixEndHelp: "원래 기록은 지우지 않고, 고친 날짜를 한 줄 더 추가합니다(가장 최근 수정 값이 마지막 날로 보입니다).",
    fixEndDone: (d: string) => `마지막 날을 ${d}(으)로 고쳤습니다(수정 줄 추가).`,
    // 예전(HS 결정 12/04)에 추가된 마지막 날 수정 줄 — 읽기 전용으로만 보인다(회의 결정 12/05: 고치기 버튼 없음)
    fixHistory: (orig: string | null, fixes: { valid_to: string | null; created_at: string | null }[]) =>
      `처음 기록: ${orig ?? "(미입력)"} → ` + fixes.map((f) => `${f.valid_to ?? ""} (${f.created_at ?? ""})`).join(" → "),
    changedTitle: "이 기간이 끝날 때 바뀐 설정",
    changedNone: "바뀐 설정이 없습니다.",
    changeKey: "설정",
    changeBefore: "바꾸기 전",
    changeAfter: "바꾼 뒤",
    rulesTitle: "이 기간의 규칙 전체",
    rulesTitleCurrent: "지금 규칙 전체",
    historyTitle: (n: number) => `검역이력 (${n}행)`,
    itemTitle: "신고건별 품목사항",
    declarationTitle: (no: number, recordNos: string[]) =>
      `신고건 ${no}${recordNos.length ? ` · 실적 ${recordNos.join(", ")}` : ""}`,
    noRows: "행이 없습니다.",
    noDeclarations: "신고건이 없습니다.",
    snapshotAt: (at: string) => `결과물 기준 시각 ${at}`,
    snapshotMissing: "결과물을 불러오지 못했습니다.",
    pending: (n: number) =>
      `보관함: 아직 올리지 못한 버전 기록 ${n}건이 이 PC에 있습니다(다음 설정 저장 때 올립니다).`,
    listLimit:
      "기록이 하나도 안 보이면 아직 기록이 없거나 조회에 실패한 것일 수 있습니다(지금은 구분할 수 없습니다).",
    retry: "다시 불러오기",
    pickShipper: "화주를 먼저 고르세요.",
    heldGroup: "이 PC에 보관(Supabase 형식 대기)",
    heldOption: (label: string, heldAt: string) =>
      `${label} · 보관 ${heldAt.slice(0, 16).replace("T", " ")}`,
    heldBadge: "이 PC에 보관 · 읽기 전용",
    heldReasons: {
      start_unknown: "시작일 미상",
      new_shipper: "새로 추가한 화주",
    } as Record<string, string>,
    // 12/09: 결과물이 실제로 기록됐을 때만 '규칙·결과물 보관됨'(규칙만 남은 기록을 완료처럼 보이지 않게)
    heldNote: (emptyReason?: string) =>
      "Supabase 기록 형식이 아직 이 기록을 받지 못해 이 PC에 보관했습니다" +
      (!emptyReason
        ? "(규칙·결과물 보관됨)."
        : emptyReason === "no_rows"
          ? "(규칙만 보관됨 · 처리한 행이 없어 결과물 없음)."
          : "(규칙만 보관됨 · 결과물 미기록, 아래 안내 참고)."),
    startUnknown: "시작일 미상",
    periodFull: (from: string | null, to: string | null) =>
      `${from ?? "시작일 미상"} ~ ${to ?? "(마지막 날 미입력)"}`,
    savedRemoteNote:
      "Supabase 기록은 시작 날짜만 남습니다(시·분·초·시간대는 이 PC의 설정 기록에만 있음).",
    yes: "켬",
    no: "끔",
    empty: "(비움)",
  },
} as const;
